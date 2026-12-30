import re
from datetime import datetime

from .text import clean, clip, width, wrap_words


def viewport(text, offset, cells):
    if width(text) <= cells:
        return text
    skip = min(offset, width(text) - cells)
    prefix = clip(text, skip)
    return clip(text[len(prefix) :], cells)


def inline(line):
    line = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 · \2", line)
    return re.sub(r"(\*\*|`|~~)(.+?)\1", r"\2", line)


def fields(line):
    return [
        inline(part.strip().replace("\\|", "|")) for part in re.split(r"(?<!\\)\|", line.strip().strip("|"))
    ]


def table(lines):
    header = fields(lines[0])
    rows = [header]
    for line in lines[2:]:
        row = fields(line)
        rows.append((row + [""] * len(header))[: len(header)])
    sizes = [max(map(width, column)) for column in zip(*rows)]
    if sum(sizes) * len(rows) > 500000:
        for line in lines:
            yield line, "normal"
        return
    for i, row in enumerate(rows):
        yield (
            " │ ".join(cell + " " * (size - width(cell)) for cell, size in zip(row, sizes)),
            "yellow" if not i else "normal",
        )
        if not i:
            yield "─┼─".join("─" * size for size in sizes), "core"


def blocks(text, cells, role, offset):
    lines = clean(text).expandtabs(4).splitlines()
    pos = 0
    previous = None
    while pos < len(lines):
        line = lines[pos]
        pos += 1
        stripped = line.strip()
        if not stripped:
            previous = None
            continue
        if pos > 1 and (previous is None or previous == "prose"):
            yield "", "normal"
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            yield clip("╭─ " + (stripped[3:] or "Code"), cells), "core"
            while pos < len(lines) and not lines[pos].strip().startswith(marker):
                code = lines[pos]
                pos += 1
                style = "notice" if code.lstrip().startswith(("#", "//", "-- ")) else "code"
                yield viewport(code, offset, cells), style
            pos += 1
            previous = "prose"
        elif (
            0 < line.count("|") <= 32
            and pos < len(lines)
            and "|" in lines[pos]
            and all(re.fullmatch(r":?-{2,}:?", p) for p in fields(lines[pos]))
        ):
            start = pos - 1
            pos += 1
            while pos < len(lines) and "|" in lines[pos]:
                pos += 1
            for row, style in table(lines[start:pos]):
                yield viewport(row, offset, cells), style
            previous = "prose"
        else:
            style = "link" if "http://" in line or "https://" in line else role
            previous = "prose"
            if re.match(r"^#{1,6} ", line):
                line = line.lstrip("# ")
                style = "yellow"
            elif line.startswith("> "):
                line = "│ " + line[2:]
                style = "link"
                previous = "quote"
            elif re.match(r"^\s*([-*+] |\d+\. )", line):
                line = re.sub(r"^(\s*)[-*+] ", r"\1• ", line)
                previous = "list"
            for part in wrap_words(inline(line), cells):
                yield clip(part, cells), style


def render(entry, columns, offset, fold):
    role = entry["role"]
    header = "a1d" if role == "user" else "A1d05"
    if isinstance(entry.get("created_at"), str):
        try:
            stamp = datetime.fromisoformat(entry["created_at"].replace("Z", "+00:00")).astimezone()
            header += stamp.strftime("  ·  %d %b %H:%M") + "  #" + str(entry["cursor"])
        except (ValueError, OverflowError, OSError):
            pass
    yield clip(header, columns), "user" if role == "user" else "core"
    for n, (line, style) in enumerate(blocks(entry["content"], max(1, columns - 2), role, offset)):
        if fold and n >= 8:
            yield clip("  …  F6 Expand", columns), "notice"
            break
        yield clip("  " + line, columns), style
    yield "─" * min(48, columns), "core"
