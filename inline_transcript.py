"""Render reading paragraphs using the starts of recognized words."""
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


def reading_paragraphs(rows):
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
            if paragraph and new_paragraph:
                result.append(paragraph.strip())
                paragraph = ""
                last_marker = paragraph_start = None
            if paragraph and pos == 0 and not paragraph[-1].isspace():
                paragraph += " "
            if start is not None and (last_marker is None or start-last_marker >= 4.75):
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
