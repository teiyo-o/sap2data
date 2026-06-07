import gc
import re
import warnings
from .layout import Cell, Row, SIGNS, WIDE, Word, compare, findGaps, groupRows, placeWords, wordsFromOcr

DPI = 250

MAX_PIXELS = 2950  # the long side of an A4 page at 250 DPI. Larger pages get a lower DPI, or they would need too much memory

FIND_PIXELS = 1280  # the long side of the copy on which lines of text are looked for

LOW_CONFIDENCE, MIN_CONFIDENCE = 0.8, 0.5

_engine = None

def readScan(path, index):
    """(rows, notes, words that were read in two ways) of one page. Only this page is turned into a picture, and the picture is gone when this returns."""
    import pypdfium2

    document = pypdfium2.PdfDocument(path)
    try:
        page = document[index]
        zoom = min(DPI / 72, MAX_PIXELS / max(page.get_size()))
        bitmap = page.render(scale=zoom)
        image = bitmap.to_numpy()[:, :, :3].copy()  # blue, green, red
        bitmap.close()
        page.close()
        del bitmap, page
    finally:
        document.close()
    found, doubts = _ocrWords(image)
    del image
    gc.collect()
    unsure = sum(score < LOW_CONFIDENCE for _, _, score in found)
    notes = [f"Page {index + 1}: {unsure} texts were hard to read"] if unsure else []
    if not found:
        notes.append(f"Page {index + 1}: no text was found")
    return readSigns(groupRows(wordsFromOcr([f[:2] for f in found], 1 / zoom), tolerance=0.35, gap=0.85)), notes, doubts

def readSigns(rows):
    """Beside an amount, a lone "E" is a "€" and a lone "f" is a "£"."""
    amount = re.compile(r"\d[\d.,']*[.,](?:\d{2,4}|--?|[–—])")
    for row in rows:
        for cell in row.cells:
            words = cell.words
            for n, word in enumerate(words):
                beside = [w.text for w in words[max(0, n - 1):n + 2] if w is not word]
                if word.text in SIGNS and any(amount.fullmatch(t) for t in beside):
                    word.text = SIGNS[word.text]
                elif word.text[0] in SIGNS and amount.fullmatch(word.text[1:]):
                    word.text = f"{SIGNS[word.text[0]]} {word.text[1:]}"
                elif word.text[-1] in SIGNS and amount.fullmatch(word.text[:-1]):
                    word.text = f"{word.text[:-1]} {SIGNS[word.text[-1]]}"
            cell.text = " ".join(w.text for w in words)
    return rows

def release():
    """Give the memory of the OCR engine back, before the language model is loaded."""
    global _engine
    _engine = None
    gc.collect()

def _ocrWords(image):
    """[(four corners, word, confidence)] of a picture, and [(word, other reading)] of the words that are not certain.

    Lines are looked for on a smaller copy, which needs far less memory, and then read in full size.
    """
    import cv2
    import numpy as np

    engine = _ocrEngine()
    for _ in range(2):
        boxes = _findLines(engine, image)
        if not len(boxes):
            return [], []
        crops = engine.get_crop_img_list(image, boxes)
        # A page that was scanned on its side or upside down is turned, and then read again
        if sum(b[3][1] - b[0][1] > 1.5 * (b[1][0] - b[0][0]) for b in boxes) * 2 > len(boxes):
            image = np.ascontiguousarray(np.rot90(image))
            continue
        widest = sorted(crops, key=lambda c: -c.shape[1])[:15]
        if sum(label == "180" for label, _ in engine.text_cls([c.copy() for c in widest])[1]) * 2 > len(widest):
            image = np.ascontiguousarray(np.rot90(image, 2))
            continue
        break
    if len(lone := _findLone(image, boxes)):
        boxes = np.concatenate([boxes, lone])
        crops += engine.get_crop_img_list(image, lone)
    texts = engine.text_rec(crops)[0]
    words, doubts, lines, pieces, single = [], [], [], [], []
    for box, crop, (text, score) in zip(boxes, crops, texts):
        text = text.strip().replace("×", "x")  # it cannot tell them apart
        if not text or score < MIN_CONFIDENCE:
            continue
        gaps = findGaps(crop) if len(text) > 2 else []
        lines.append((box, text, float(score), gaps, len(pieces) if gaps else len(single)))
        if not gaps:  # nothing to read word by word, so the second reading gets a slightly different picture
            single.append(cv2.copyMakeBorder(cv2.GaussianBlur(crop, (3, 3), 0), *[max(2, crop.shape[0] // 10)] * 4, cv2.BORDER_REPLICATE))
        edges = [0, *(x for gap in gaps for x in gap), 1]
        for a, b in zip(edges[::2], edges[1::2]) if gaps else ():
            pad = 0.1 * crop.shape[0]
            pieces.append(crop[:, max(0, int(a * crop.shape[1] - pad)):int(b * crop.shape[1] + pad)])
    read = [t[0] for t in engine.text_rec(pieces)[0]] if pieces else []
    again = [t[0] for t in engine.text_rec(single)[0]] if single else []
    for box, text, score, gaps, first in lines:
        shape = np.linalg.norm(box[3] - box[0]) / max(1.0, np.linalg.norm(box[1] - box[0]))
        placed = placeWords(text, read[first:first + len(gaps) + 1] if gaps else [], gaps, shape)
        doubts += compare([p[0] for p in placed], text, "".join(read[first:first + len(gaps) + 1]) if gaps else again[first])
        for part, a, b in placed:
            top, bottom = box[1] - box[0], box[2] - box[3]
            words.append(([box[0] + a * top, box[0] + b * top, box[3] + b * bottom, box[3] + a * bottom], part, score))
    return words, doubts

def _findLines(engine, image):
    """The corners of every line of text."""
    import cv2
    import numpy as np

    shrink = min(1.0, FIND_PIXELS / max(image.shape[:2]))
    small = cv2.resize(image, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA) if shrink < 1 else image
    boxes, _ = engine.text_det(small)
    return np.array(boxes, np.float32) / shrink if boxes is not None and len(boxes) else []

def _findLone(image, boxes):
    """The corners of short texts that _findLines overlooked, such as a lone digit: ink of the size of letters outside all lines."""
    import cv2
    import numpy as np

    high = float(np.median(np.linalg.norm(boxes[:, 3] - boxes[:, 0], axis=1)))
    _, ink = cv2.threshold(cv2.GaussianBlur(image[:, :, 1], (5, 5), 0), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    for box in boxes:
        cv2.fillPoly(ink, [box.astype(np.int32)], 0)
    # Drawn lines go first. Then the letters of one word grow together
    _, marks, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    drawn = (stats[:, 3] > 1.3 * high) | (stats[:, 2] > 3 * high)
    drawn[0] = False
    ink[drawn[marks]] = 0
    del marks
    joined = cv2.dilate(ink, np.ones((3, max(3, int(high * 0.35))), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    found = []
    for x, y, w, h, _ in stats[1:]:
        if 0.35 * high < h < 1.3 * high and w < 5 * high and ink[y:y + h, x:x + w].mean() > 0.12 * 255:
            if x > 2 and y > 2 and x + w < ink.shape[1] - 2 and y + h < ink.shape[0] - 2:
                up, side = max(0.0, (high - h) / 2), 0.15 * high
                found.append([(x - side, y - up), (x + w + side, y - up), (x + w + side, y + h + up), (x - side, y + h + up)])
    return np.array(found[:200], np.float32).reshape(-1, 4, 2)

def _ocrEngine():
    """Loaded only when the first scan comes in."""
    global _engine
    if _engine is None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1, rec_batch_num=1)
    return _engine
