import gc
import re
import warnings
from math import hypot
from pathlib import Path
from .layout import Cell, Row, SIGNS, WIDE, Word, compare, doubted, findGaps, groupRows, placeWords, wordsFromOcr

DPI = 250

MAX_PIXELS = 2950  # the long side of an A4 page at 250 DPI. Larger pages get a lower DPI, or they would need too much memory

FIND_PIXELS = 1280  # the long side of the copy on which lines of text are looked for

SAME = str.maketrans("×：（）", "x:()")  # it cannot tell these apart

LOW_CONFIDENCE, MIN_CONFIDENCE = 0.8, 0.5

SURE_LETTER = 0.8  # below this, a letter counts as not certain

UNEVEN = 0.85  # the paper is this much darker in one place than in another

READER = Path(__file__).resolve().parent / "ocr_model"  # reads French accents. The one in the OCR package does not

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
    """Beside an amount, a lone "E" is a "€" and a lone "f" is a "£". An "S" is a "$" if a "$" is printed elsewhere, or if most amounts have one."""
    amount = re.compile(r"\d[\d.,']*[.,](?:\d{2,4}|--?|[–—])")
    texts = [w.text for row in rows for cell in row.cells for w in cell.words]
    dollars = sum(bool(re.fullmatch(r"S|S?\d[\d.,']*[.,]\d{2,4}S?", t) and "S" in t) for t in texts)
    signs = SIGNS | {"S": "$"} if "$" in "".join(texts) or dollars > 2 else SIGNS
    for row in rows:
        for cell in row.cells:
            words = cell.words
            for n, word in enumerate(words):
                beside = [w.text for w in words[max(0, n - 1):n + 2] if w is not word]
                if word.text in signs and any(amount.fullmatch(t) for t in beside):
                    word.text = signs[word.text]
                elif word.text[0] in signs and amount.fullmatch(word.text[1:]):
                    word.text = f"{signs[word.text[0]]} {word.text[1:]}"
                elif word.text[-1] in signs and amount.fullmatch(word.text[:-1]):
                    word.text = f"{word.text[:-1]} {signs[word.text[-1]]}"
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
    image = _evenLight(image)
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
    boxes, cuts = _cutAtLines(image, boxes)
    if cuts:
        crops = engine.get_crop_img_list(image, boxes)
    if len(lone := _findLone(image, boxes)):
        lone, more = _cutAtLines(image, lone, boxes)
        cuts += more
        keep = [n for n, box in enumerate(boxes) if not any(_inside(box, other) for other in lone)]  # it was found, but only a part of it
        boxes = np.concatenate([boxes[keep], lone])
        crops = [crops[n] for n in keep] + list(engine.get_crop_img_list(image, lone))
    if apart := _partBoxes(image, boxes):
        boxes = np.array(list(apart.values()), np.float32)
        crops = [crops[n] if n >= 0 else engine.get_crop_img_list(image, [box])[0] for n, box in zip(apart, boxes)]
    texts = _read(engine, crops)
    words, doubts, lines, pieces, single = [], [], [], [], []
    for box, crop, (text, score, sure) in zip(boxes, crops, texts):
        if not text or score < MIN_CONFIDENCE:
            continue
        gaps = findGaps(crop) if len(text) > 2 else []
        lines.append((box, text, score, sure, gaps, len(pieces) if gaps else len(single)))
        if not gaps:  # nothing to read word by word, so the second reading gets a slightly different picture
            single.append(cv2.copyMakeBorder(cv2.GaussianBlur(crop, (3, 3), 0), *[max(2, crop.shape[0] // 10)] * 4, cv2.BORDER_REPLICATE))
        edges = [0, *(x for gap in gaps for x in gap), 1]
        for a, b in zip(edges[::2], edges[1::2]) if gaps else ():
            pad = 0.1 * crop.shape[0]
            pieces.append(crop[:, max(0, int(a * crop.shape[1] - pad)):int(b * crop.shape[1] + pad)])
    read, again = _read(engine, pieces), _read(engine, single)
    for box, text, score, sure, gaps, first in lines:
        shape = np.linalg.norm(box[3] - box[0]) / max(1.0, np.linalg.norm(box[1] - box[0]))
        parts = read[first:first + len(gaps) + 1] if gaps else [again[first]]
        placed = placeWords(text, [p[0] for p in parts] if gaps else [], gaps, shape)
        doubts += doubted([p[0] for p in placed], (text, sure), ("".join(p[0] for p in parts), "".join(p[2] for p in parts)))
        for part, a, b in placed:
            top, bottom = box[1] - box[0], box[2] - box[3]
            words.append(([box[0] + a * top, box[0] + b * top, box[3] + b * bottom, box[3] + a * bottom], part, score))
    return words + [(cut, "|", 1.0) for cut in cuts], doubts  # groupRows() starts a new cell at every "|"

def _inside(box, other):
    """Does the first box lie in the other one, for the most part?"""
    (a, b), (c, d) = box.min(axis=0), box.max(axis=0)
    (e, f), (g, h) = other.min(axis=0), other.max(axis=0)
    return max(0, min(c, g) - max(a, e)) * max(0, min(d, h) - max(b, f)) > 0.6 * (c - a) * (d - b)

def _partBoxes(image, boxes):
    """{number of a box: box}, so that no letter lies in two of them and is read twice. None if there is nothing to change. Changed boxes have negative numbers.

    Two texts are parted in the white between them. Without such a white, the two boxes hold parts of one word, and become one.
    """
    import cv2
    import numpy as np

    result, changed = {n: box.copy() for n, box in enumerate(boxes)}, set()
    left, right = boxes[:, [0, 3], 0].mean(axis=1), boxes[:, [1, 2], 0].mean(axis=1)
    top, bottom = boxes[:, :, 1].min(axis=1), boxes[:, :, 1].max(axis=1)
    for a in np.argsort(left).tolist():
        for b in np.flatnonzero((left > left[a]) & (left < right[a] - 1) & (right > right[a] + 1) & (top < bottom[a]) & (bottom > top[a])).tolist():
            if a not in result or b not in result:
                continue
            one, two = result[a], result[b]
            begin, end = float(two[[0, 3], 0].mean()), float(one[[1, 2], 0].mean())  # both boxes cover what lies between
            up, down = max(one[1][1], two[0][1]), min(one[2][1], two[3][1])
            high = min(one[2][1] - one[1][1], two[3][1] - two[0][1])
            if end - begin <= 1 or down - up < 0.6 * high:
                continue
            x0, x1 = int(max(one[:, 0].min(), begin - 1.5 * high, 0)), int(min(two[:, 0].max(), end + 1.5 * high))
            part = image[max(0, int(up + 0.1 * high)):max(1, int(down - 0.1 * high)), x0:x1, 1]
            if not part.size:
                continue
            _, ink = cv2.threshold(part, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            dark = np.flatnonzero(ink.sum(axis=0) > 0.05 * high) + x0
            if not ((dark > begin) & (dark < end)).any():
                continue  # they only share white
            white = [(q - p, float(p), float(q)) for p, q in zip(dark, dark[1:]) if p < end + 0.3 * high and q > begin - 0.3 * high]
            size, start, stop = max(white, default=(0, 0, 0))
            if size > 0.23 * high:
                middle = (start + stop) / 2
                _move(one, 1, min(max(end, start + 2), middle))
                _move(two, 0, max(min(begin, stop - 2), middle))
                changed |= {a, b}
            else:
                _move(one, 1, float(two[[1, 2], 0].mean()))
                right[a] = right[b]
                del result[b]
                changed = changed - {b} | {a}
    return {-1 - n if n in changed else n: box for n, box in result.items()} if changed else None

def _move(box, side, x):
    """Move the left (0) or right (1) side of a box to x, along its text."""
    for near, far in ((0, 1), (3, 2)) if side == 0 else ((1, 0), (2, 3)):
        share = (x - box[far][0]) / ((box[near][0] - box[far][0]) or 1)
        box[near] = box[far] + share * (box[near] - box[far])

def _read(engine, crops):
    """[(text, confidence, the same text with "?" for every letter that is not certain)] of pictures of lines."""
    result = []
    for text, score, *more in engine.text_rec(crops, return_word_box=True)[0] if crops else ():
        letters = more[0][4] if more else [0.0] * len(text)
        sure = "".join(c if p >= SURE_LETTER else "?" for c, p in zip(text, letters))
        for at in reversed([m.start() for m in re.finditer("œe", text)]):  # it reads "œ" as "œe", which is in no word
            text, sure = text[:at + 1] + text[at + 2:], sure[:at] + ("?" if "?" in sure[at:at + 2] else "œ") + sure[at + 2:]
        text, sure = (t.strip().translate(SAME) for t in (text, sure))
        result.append((text, float(score), sure))
    return result

def _evenLight(image):
    """A photo can be much darker on one side. Then every spot is divided by the brightness of the paper around it."""
    import cv2
    import numpy as np

    high, wide = image.shape[:2]
    small = cv2.resize(image[:, :, 1], None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA)
    paper = cv2.GaussianBlur(cv2.dilate(small, np.ones((21, 21), np.uint8)), (0, 0), 8)
    dark, light = np.percentile(paper, (5, 95))
    if dark > UNEVEN * light:
        return image
    paper = cv2.resize(np.maximum(paper, int(0.35 * light)), (wide, high))  # a black picture stays black
    return cv2.merge([cv2.divide(image[:, :, n], paper, scale=250) for n in range(3)])

def _findLines(engine, image):
    """The corners of every line of text."""
    import cv2
    import numpy as np

    shrink = min(1.0, FIND_PIXELS / max(image.shape[:2]))
    small = cv2.resize(image, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA) if shrink < 1 else image
    boxes, _ = engine.text_det(small)
    if boxes is None or not len(boxes):
        return []
    boxes = np.array(boxes, np.float32) / shrink
    for box in boxes:  # around a lone digit, the frame can stand on one of its corners
        (wide, up), (across, down) = box[1] - box[0], box[3] - box[0]
        sizes = sorted((hypot(wide, up), hypot(across, down)))
        if sizes[1] < 2 * sizes[0] and min(abs(wide), abs(up)) > 0.3 * max(abs(wide), abs(up)):
            (a, b), (c, d) = box.min(axis=0), box.max(axis=0)
            box[:] = (a, b), (c, b), (c, d), (a, d)
    return boxes

def _cutAtLines(image, boxes, others=None):
    """(the boxes, cut where a drawn line of a table goes through them, [the corners of these places]).

    The headings of a table with borders stand so close that they are found as one line of text. others: boxes that tell the usual height.
    """
    import cv2
    import numpy as np

    usual = boxes if others is None else others
    high = float(np.median(np.linalg.norm(usual[:, 3] - usual[:, 0], axis=1)))
    _, ink = cv2.threshold(image[:, :, 1], 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    tall = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(9, int(high * 1.2)), 1), np.uint8))
    tall &= ~cv2.morphologyEx(tall, cv2.MORPH_OPEN, np.ones((1, max(4, int(high * 0.35))), np.uint8))  # a line is thin, a coloured background is not
    count, marks, stats, _ = cv2.connectedComponentsWithStats(tall, connectivity=8)
    drawn = [(n, x, y, w, h) for n, (x, y, w, h, _) in enumerate(stats) if n and h > 1.5 * high]
    if not drawn:
        return boxes, []
    result, cuts = [], []
    for box in boxes:
        (x0, top), (x1, bottom) = box.min(axis=0), box.max(axis=0)
        size, wide = float(np.linalg.norm(box[3] - box[0])), float(np.linalg.norm(box[1] - box[0]))
        places, behind = [], []
        for n, x, y, w, h in drawn:
            if h > 1.3 * size and y < top + 0.25 * size and y + h > bottom - 0.25 * size and x + w > x0 and x < x1 + 1.2 * size:
                middle = min(max(int((top + bottom) / 2), y), y + h - 1)
                across = np.flatnonzero(marks[middle, x:x + w] == n)
                if len(across):
                    a, b = x + float(across[0]) - 1.5, x + float(across[-1]) + 2.5
                    (places if a < x1 else behind).append((a, b))  # behind: it keeps this text apart from the next one
        edges = [0.0]
        for a, b in sorted(places):  # a line at the edge of the text would be read as a "1"
            a, b = max((a - x0) / wide, edges[-1]), min((b - x0) / wide, 1.0)
            if a < b:
                edges += [a, b]
        edges.append(1.0)
        across, along = box[1] - box[0], box[2] - box[3]
        part = lambda a, b: [box[0] + a * across, box[0] + b * across, box[3] + b * along, box[3] + a * along]
        result += [part(a, b) for a, b in zip(edges[::2], edges[1::2]) if (b - a) * wide > 0.25 * size]
        cuts += [part(a, b) for a, b in [*zip(edges[1::2], edges[2::2]), *(((a - x0) / wide, (b - x0) / wide) for a, b in behind)]]
    return np.array(result, np.float32), cuts

def _findLone(image, boxes):
    """The corners of texts that _findLines overlooked, such as a lone digit: ink of the size of letters outside all lines."""
    import cv2
    import numpy as np

    high = float(np.median(np.linalg.norm(boxes[:, 3] - boxes[:, 0], axis=1)))
    _, ink = cv2.threshold(cv2.GaussianBlur(image[:, :, 1], (5, 5), 0), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    tall = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((int(high * 1.5), 1), np.uint8))  # between two texts, a short piece of a drawn line looks like a "1"
    tall &= ~cv2.morphologyEx(tall, cv2.MORPH_OPEN, np.ones((1, max(4, int(high * 0.35))), np.uint8))
    ink[cv2.dilate(tall, np.ones((3, 9), np.uint8)) > 0] = 0
    flat = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, int(high * 1.5)), np.uint8))
    flat &= ~cv2.morphologyEx(flat, cv2.MORPH_OPEN, np.ones((max(4, int(high * 0.25)), 1), np.uint8))
    ink[cv2.dilate(flat, np.ones((5, 3), np.uint8)) > 0] = 0
    del tall, flat
    for box in boxes:
        cv2.fillPoly(ink, [box.astype(np.int32)], 0)
    # Drawn lines go first. Then the letters of one word grow together
    _, marks, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    wide, tall, area = stats[:, 2], stats[:, 3], stats[:, 4]
    drawn = (tall > 1.3 * high) | (wide > 3 * high) & ((tall < 0.35 * high) | (area < 0.2 * wide * tall) | (wide > 30 * high))  # the letters of a blurred word touch, but it is no thin line
    drawn[0] = False
    ink[drawn[marks]] = 0
    del marks
    joined = cv2.dilate(ink, np.ones((max(3, int(high * 0.2)), max(3, int(high * 0.35))), np.uint8))  # a thin "2" can fall into two pieces
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    found = []
    for x, y, w, h, _ in stats[1:]:
        if 0.35 * high < h < 1.3 * high and w < 30 * high and ink[y:y + h, x:x + w].mean() > 0.07 * 255:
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
            _engine = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1, rec_batch_num=1,
                               rec_model_path=str(READER / "PP-OCRv6_small_rec.onnx"), rec_keys_path=str(READER / "letters.txt"))
    return _engine
