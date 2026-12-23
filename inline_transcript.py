"""Render reading paragraphs using the starts of recognized words."""
from bisect import bisect_right
from difflib import SequenceMatcher
import re

TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)
SENTENCE_END = re.compile(r"""[.!?۔؟。！？…]["'”’»)]*$""")


def marker(seconds):
    minutes, second = divmod(int(seconds), 60)
    hours, minute = divmod(minutes, 60)
    clock = f"{hours}:{minute:02}:{second:02}" if hours else f"{minute}:{second:02}"
    return f"({clock})"


def anchors(row, text):
    words = row.get("words") or []
    raw = "".join(word for _, _, word in words)
    original = raw.strip()
    offset = -(len(raw) - len(raw.lstrip()))
    positions = {}
    for start, end, word in words:
        if word.strip() and any(char.isalnum() for char in word):
            pos = offset + len(word) - len(word.lstrip())
            positions[pos] = (start, end)
        offset += len(word)
    if original == text:
        return positions
    # Re-anchor matching words after an edit. New text has no measured onset.
    before = list(TOKEN.finditer(original))
    after = list(TOKEN.finditer(text))
    matcher = SequenceMatcher(None, [t[0].casefold() for t in before],
                              [t[0].casefold() for t in after], autojunk=False)
    matched = {}
    for i, j, size in matcher.get_matching_blocks():
        for k in range(size):
            timing = positions.get(before[i+k].start())
            if timing:
                matched[after[j+k].start()] = timing
    return matched


class ShortGaps:
    """Choose markers 2 to 4 displayed seconds apart, half of them 2 and half 4."""

    def __init__(self, rows):
        self.starts = sorted(start for row in rows for start, _ in
                             anchors(row, row["text"].strip()).values())
        self.twos = self.fours = 0

    def due(self, last, start):
        gap = int(start) - int(last)
        if gap < 2:
            return False
        if gap >= (2 if self.twos <= self.fours else 4):
            return True
        # Take a shorter gap when waiting for the next word would exceed 4.
        i = bisect_right(self.starts, start)
        return i == len(self.starts) or int(self.starts[i]) - int(last) > 4

    def record(self, last, start):
        gap = int(start) - int(last)
        self.twos += gap == 2
        self.fours += gap == 4


def reading_paragraphs(rows, short=False):
    """Mark about every 5 seconds, or every 2 to 4 seconds when short."""
    gaps = ShortGaps(rows) if short else None
    shown = None
    result = []
    paragraph = ""
    last_marker = previous_end = paragraph_start = None
    for row in rows:
        text = row["text"].strip()
        if not text:
            continue
        points = anchors(row, text)
        points.setdefault(0, (row["start"], row["start"]))
        # Explicit line breaks belong to the editor. Honor them even when
        # an inserted line has no surviving word-time anchor.
        breaks = {m.end() for m in re.finditer(r"\n\s*(?=\S)", text)}
        offsets = sorted(points.keys() | breaks)
        for i, pos in enumerate(offsets):
            piece = text[pos:offsets[i+1] if i+1 < len(offsets) else len(text)]
            timing = points.get(pos)
            start = timing[0] if timing else None
            new_paragraph = pos in breaks
            if paragraph and start is not None:
                new_paragraph |= (pos == 0 and previous_end is not None
                                  and start - previous_end >= 1.5)
                new_paragraph |= (paragraph_start is not None and start-paragraph_start >= 16
                                  and bool(SENTENCE_END.search(paragraph.rstrip())))
                # A paragraph opens with a marker, so wait until one fits.
                if gaps and shown is not None and int(start) - int(shown) < 2:
                    new_paragraph = pos in breaks
            if paragraph and new_paragraph:
                result.append(paragraph.strip())
                paragraph = ""
                last_marker = paragraph_start = None
            if paragraph and pos == 0 and not paragraph[-1].isspace():
                paragraph += " "
            if start is not None and (last_marker is None or (
                    gaps.due(last_marker, start) if gaps else start-last_marker >= 4.75)):
                if gaps and shown is not None:
                    gaps.record(shown, start)
                shown = start
                if paragraph and not paragraph[-1].isspace():
                    paragraph += " "
                paragraph += marker(start) + " "
                last_marker = start
                if paragraph_start is None:
                    paragraph_start = start
            paragraph += piece.rstrip("\r\n")
            if timing:
                previous_end = timing[1]
        previous_end = row["end"]
    if paragraph:
        result.append(paragraph.strip())
    return result
