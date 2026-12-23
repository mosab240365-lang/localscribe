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


def reading_paragraphs(rows, short=False):
    if short:
        return short_paragraphs(rows)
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


def timed_pieces(rows):
    """Yield (time, text, starts row, follows a line break) for every word.

    Words without a measured time, such as edited ones, get an estimate from
    their position between the nearest measured words.
    """
    latest = 0
    for row in rows:
        text = row["text"].strip()
        if not text:
            continue
        points = {pos: start for pos, (start, _) in anchors(row, text).items()}
        points.setdefault(0, row["start"])
        points[len(text)] = max(row["end"], *points.values())
        known = sorted(points)
        breaks = {m.end() for m in re.finditer(r"\n\s*(?=\S)", text)}
        offsets = sorted({m.start() for m in re.finditer(r"\S+", text)} | set(known[:-1]))
        for i, pos in enumerate(offsets):
            right = bisect_right(known, pos)
            before, after = known[right-1], known[right]
            share = (pos-before) / (after-before)
            latest = max(latest, points[before] + share*(points[after]-points[before]))
            end = offsets[i+1] if i+1 < len(offsets) else len(text)
            piece = text[pos:end]
            yield latest, piece + " " if end == len(text) else piece, pos == 0, pos in breaks


def short_marks(rows):
    """Yield (second or None, text, new paragraph) with strict 2 to 4 second marks.

    Marks aim for equal numbers of 2 and 4 second gaps. A silence longer than
    4 seconds gets marks of its own, with empty text.
    """
    pieces = list(timed_pieces(rows))
    if not pieces:
        return
    finish = max(row["end"] for row in rows if row["text"].strip())
    row_ends = iter([row["end"] for row in rows if row["text"].strip()])
    last = row_end = paragraph_start = None
    counts = {2: 0, 3: 0, 4: 0}
    so_far = ""
    for i, (time, text, row_start, line_break) in enumerate(pieces):
        second = int(time)
        previous_end = row_end
        if row_start:
            row_end = next(row_ends)
        if last is None:
            yield second, text, False
            last, paragraph_start, so_far = second, time, text
            continue
        filled = False
        while second-last > 4:
            step = 2 if counts[2] <= counts[4] else 4
            if second-last-step == 1:
                step = 3
            last += step
            counts[step] += 1
            filled = True
            yield last, "", False
        gap = second-last
        paragraph = gap >= 2 and (
            (row_start and time-previous_end >= 1.5)
            or (time-paragraph_start >= 16 and bool(SENTENCE_END.search(so_far.rstrip()))))
        upcoming = pieces[i+1][0] if i+1 < len(pieces) else finish
        due = gap >= 2 and (filled or paragraph or int(upcoming)-last > 4
                            or gap >= (2 if counts[2] <= counts[4] else 4))
        if due:
            counts[gap] += 1
            last = second
        paragraph = paragraph or line_break
        if paragraph:
            paragraph_start = time
        yield (second if due else None), text, paragraph
        so_far = text


def short_paragraphs(rows):
    result = [""]
    for second, text, new_paragraph in short_marks(rows):
        if new_paragraph:
            result.append("")
        if second is not None and result[-1] and not result[-1][-1].isspace():
            result[-1] += " "
        if second is not None:
            result[-1] += marker(second) + " "
        result[-1] += text
    return [p.strip() for p in result if p.strip()]


def short_rows(rows):
    """Segments that run from one 2 to 4 second mark to the next."""
    result = []
    for second, text, _ in short_marks(rows):
        if second is not None:
            if result:
                result[-1]["end"] = second
            result.append(dict(start=second, end=second, text=""))
        result[-1]["text"] += text
    if result:
        finish = max(row["end"] for row in rows if row["text"].strip())
        last = result[-1]
        last["end"] = last["start"] + min(4, max(2, finish-last["start"]))
    for row in result:
        row["text"] = " ".join(row["text"].split())
    return [row for row in result if row["text"]]
