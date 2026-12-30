import unicodedata


def clean(text):
    return "".join(
        c if c in "\n\t" or c.isprintable() else " "
        for c in text
        if c in "\n\t" or c.isprintable() or unicodedata.category(c) == "Zs"
    )


def cells(char):
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1


def width(text):
    return sum(map(cells, text))


def clip(text, limit):
    total = 0
    for index, char in enumerate(text):
        total += cells(char)
        if total > limit:
            return text[:index]
    return text


def wrap_words(line, limit):
    start = 0
    while start < len(line):
        end = start
        used = 0
        while end < len(line):
            used += cells(line[end])
            if used > limit:
                break
            end += 1
        end = max(start + 1, end)
        if end < len(line) and not line[end].isspace():
            cut = line.rfind(" ", start, end)
            if cut > start:
                end = cut
        yield line[start:end]
        start = end
        while start < len(line) and line[start] == " ":
            start += 1
