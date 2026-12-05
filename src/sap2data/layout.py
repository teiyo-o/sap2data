"""Group positioned words into rows and cells and compare OCR readings."""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from math import atan2, cos, hypot, sin
from statistics import median

SIGNS = {"€": "€", "£": "£", "$": "$", "E": "€", "e": "€", "C": "€", "c": "€", "∈": "€", "f": "£"}  # the OCR model does not know € and £ well
WIDE = 0.65  # inside a number, only a gap this wide is a space, as a share of the height
CAN_CHANGE = set("aceiouœæ'’.,")  # letters that can lose an accent, and signs that OCR mixes up without a doubt

@dataclass(slots=True)
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def mid(self):
        return (self.top + self.bottom) / 2

    @property
    def height(self):
        return self.bottom - self.top

@dataclass(slots=True)
class Cell:
    """Words that stand close together, such as a label, an amount or a description."""

    text: str
    x0: float
    x1: float
    words: list

@dataclass(slots=True)
class Row:
    cells: list
    top: float
    bottom: float

    @property
    def text(self):
        """Cells are kept apart by two spaces, words in a cell by one."""
        return "  ".join(c.text for c in self.cells)

    @property
    def height(self):
        return self.bottom - self.top

def groupRows(words, tolerance=0.5, gap=0.65):
    """Cluster words into rows by Y, then sort each row by X.

    tolerance: how far the middle of a word may be from the middle of its row, as a share of the text height.
    gap: a space wider than this share of the text height starts a new cell.
    """
    rows = []
    for word in sorted(words, key=lambda w: w.mid):
        if rows and word.mid - median(w.mid for w in rows[-1]) < tolerance * min(word.height, rows[-1][-1].height):
            rows[-1].append(word)
        else:
            rows.append([word])

    result = []
    for row in rows:
        cells, last = [], None
        for word in sorted(row, key=lambda w: w.x0):
            if word.text == "|":  # a drawn column line
                last = None
                continue

            if last and word.x0 - last.x1 <= gap * word.height:
                cells[-1] = Cell(
                    f"{cells[-1].text} {word.text}",
                    cells[-1].x0,
                    max(cells[-1].x1, word.x1),
                    [*cells[-1].words, word],
                )
            else:
                cells.append(Cell(word.text, word.x0, word.x1, [word]))

            last = word

        if cells:
            result.append(Row(cells, min(w.top for w in row), max(w.bottom for w in row)))

    return result

def findGaps(crop, sure=0.23, maybe=0.15):
    """The spaces in the picture of one line of text: [(start, end)] as shares of its width.

    sure: white wider than this share of the height is a space. maybe: from here on it is one if it is much wider than the
    usual white between the letters of this line.
    """
    import cv2
    import numpy as np

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    height, width = gray.shape
    _, ink = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if ink.mean() > 0.5:  # white text on a dark background
        ink = 1 - ink

    inner = ink[int(height * 0.1):max(1, int(height * 0.9))]  # without lines above or below the text
    dark = np.flatnonzero(inner.sum(axis=0) > 0.03 * height)
    white = [(float(a), float(b)) for a, b in zip(dark, dark[1:]) if b - a > 1]
    usual = median(b - a for a, b in white) if white else 0
    return [
        (a / width, b / width)
        for a, b in white
        if b - a > sure * height or b - a > max(maybe * height, 2.6 * usual)
    ]

def placeWords(text, parts, gaps, shape):
    """Put the spaces back into a line of text: [(word, start, end)], with positions as shares of its width.

    OCR reads the characters of a whole line well, but loses spaces. parts: the same line, read word by word.
    gaps: the white between those words. shape: the height of the line divided by its width.
    """
    # A piece that OCR cannot read, such as a currency sign, becomes a part of the space around it
    kept = [n for n, part in enumerate(parts) if part.strip()]
    gaps = [(gaps[a][0], gaps[b - 1][1]) for a, b in zip(kept, kept[1:])]
    parts = [parts[n] for n in kept]
    solid, sizes = text.replace(" ", ""), [len(p.replace(" ", "")) for p in parts]
    if sum(sizes) == len(solid) + 1 and any(p.strip() in SIGNS for p in parts):  # a currency sign that is lost when the whole line is read at once
        lost = next(n for n, p in enumerate(parts) if p.strip() in SIGNS)
        solid = solid[:sum(sizes[:lost])] + parts[lost].strip() + solid[sum(sizes[:lost]):]

    if gaps and sum(sizes) != len(solid) and sum(c.isalpha() for c in solid) > len(solid) / 2:
        # Letters got lost in one of the two readings. Word by word, OCR reads long texts better
        edges = [0.0, *(x for gap in gaps for x in gap), 1.0]
        return [(part.strip(), a, b) for part, a, b in zip(parts, edges[::2], edges[1::2])]

    if not gaps or 0 in sizes or sum(sizes) != len(solid):
        # Inside a number, only believe a space where the picture has a wide one
        def wide(match):
            at = match.start() / len(text)
            return any(b - a >= WIDE * shape and a - 1.5 / len(text) < at < b + 1.5 / len(text) for a, b in gaps)

        text = re.sub(r"(?<=[\d.,]) (?=[\d.,])", lambda m: " " if wide(m) else "", text)
        return [
            (m[0], m.start() / len(text), m.end() / len(text))
            for m in re.finditer(r"\S+?(?:(?<=\d)(?=[A-Z][a-z]{3})|(?=\s|$))", text)
        ]

    words, start, end, x = [], 0, 0, 0.0
    for size, gap in zip(sizes, [*gaps, None]):
        end += size
        # There is much white around a "1" and a comma: inside a number, only a wide gap is a space
        if (gap and set(solid[end - 1] + solid[end]) <= set("0123456789.,'-/") and gap[1] - gap[0] < WIDE * shape):
            continue

        words.append((solid[start:end], x, gap[0] if gap else 1.0))
        start, x = end, gap[1] if gap else 1.0

    return words

def _tilt(boxes):
    """The angle at which the most texts stand beside each other on one line. The boxes alone are not exact enough."""
    wide = [angle for _, _, _, width, height, angle in boxes if width > 4 * height]
    if not wide:
        return 0.0

    rough, best = median(wide), (0.0, 0.0)
    pairs = [
        (b[1] - a[1], b[2] - a[2], (a[4] + b[4]) / 2)
        for n, a in enumerate(boxes)
        for b in boxes[n + 1:]
        if abs(b[1] - a[1]) > (a[3] + b[3]) / 2 and abs(b[2] - a[2]) < 0.15 * abs(b[1] - a[1]) + a[4]
    ]
    for step in range(-40, 41):
        angle = rough + step * 0.0005
        score = sum(max(0.0, 1 - abs(dy - dx * angle) / (0.3 * h)) for dx, dy, h in pairs) - abs(step) * 1e-6
        best = max(best, (score, angle))

    return best[1] if best[0] > 0 else rough

def wordsFromOcr(found, scale=1.0):
    """Turn OCR results, (four corners, text), into straight words. Undoes the tilt of the scan.

    scale: PDF points per pixel.
    """
    boxes = []
    for corners, text in found or []:
        if text.strip():
            (ax, ay), (bx, by), (cx, cy), (dx, dy) = corners
            boxes.append(
                (
                    text.strip(),
                    (ax + bx + cx + dx) / 4,
                    (ay + by + cy + dy) / 4,
                    hypot(bx - ax, by - ay),
                    hypot(dx - ax, dy - ay),
                    atan2(by - ay, bx - ax),
                )
            )

    tilt = _tilt(boxes)
    words = []
    for text, x, y, width, height, _ in boxes:
        x, y = x * cos(tilt) + y * sin(tilt), y * cos(tilt) - x * sin(tilt)
        words.append(
            Word(
                text,
                (x - width / 2) * scale,
                (x + width / 2) * scale,
                (y - height / 2) * scale,
                (y + height / 2) * scale,
            )
        )

    return words

def _plain(text):
    """Without spaces."""
    return "".join(text.replace("×", "x").split())

def compare(words, *readings):
    """The words in which one of the two readings of a line has other letters or digits: [(word, that reading of it)]."""
    whole, starts, found = "".join(_plain(w) for w in words), [], {}
    at = 0
    for word in words:
        starts.append((at, at := at + len(_plain(word))))

    for reading in map(_plain, readings):
        blocks = SequenceMatcher(None, whole.lower(), reading.lower(), autojunk=False).get_matching_blocks()
        same = {a + n: b + n for a, b, size in blocks for n in range(size)}
        for word, (a, b) in zip(words, starts):
            digits = any(c.isdigit() for c in word)
            matter = [n for n in range(a, b) if whole[n].isalnum() or digits and a < n < b - 1]
            if not matter:
                continue

            there = [same.get(n) for n in matter]
            if (
                None in there
                or there[-1] - there[0] != matter[-1] - matter[0]
                and (
                    digits
                    or any(
                        c.isalnum()
                        for n, m in zip(range(there[0], there[-1] + 1), reading[there[0]:])
                        if n not in there
                        for c in m
                    )
                )
            ):
                near = [m for m in there if m is not None]
                found[word] = reading[min(near):max(near) + 1] if near else "nothing"

    return list(found.items())

def doubted(words, first, second):
    """The words that the two readings of a line do not confirm: [(word, the other reading of it)].

    first, second: (text, the same text with "?" for uncertain letters). A letter is confirmed if one of the readings is certain of it.
    """
    found = dict(compare(words, first[0], second[0]))
    weak = dict(compare(words, second[1]))
    return list((dict(w for w in compare(words, first[1]) if w[0] in weak) | found).items())

def isConfirmed(word, other, looks, accents):
    """Do closer looks at a word that is in doubt show the same word again?

    looks: [(text, the same text with "?" for uncertain letters)]. All of them must agree. They never replace a word, they only confirm it.
    accents: is this text French? Then all looks can lose the same accent, and where that is possible, no letter may be uncertain.
    """
    bare = lambda text: _plain(text).replace("’", "'")
    if not looks or any(bare(text) != bare(word) for text, _ in looks):
        return False

    if (
        " " not in word
        and any(c.isdigit() for c in word)
        and any(re.search(r"\d [^\W\d]{2}|[^\W\d]{2} \d", text) for text, _ in looks)
    ):
        return False  # "26/08744foryou": the closer looks see the spaces that are lost here

    if all("?" not in sure for _, sure in looks):
        return True

    a, b = _plain(word), _plain(other)
    parts = [
        (a[i:j], b[k:l])
        for kind, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
        if kind != "equal"
    ]
    unclear = {
        unicodedata.normalize("NFKD", c)[0].lower() if accents else c
        for one, two in parts
        for c in one + two
        if c != "?"
    }
    return any(one for one, _ in parts) and not (
        unclear & (CAN_CHANGE if accents else {".", ","}) or any(not c.isascii() for c in unclear)
    )
