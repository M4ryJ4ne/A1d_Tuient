import os
import sys

NORMAL, USER, CORE, NOTICE, ERROR, BACKGROUND = range(6)
PALETTE = ((255, 248, 248, 242), (212, 255, 121, 198), (141, 189, 147, 249),
           (215, 255, 184, 108), (203, 255, 85, 85), (236, 40, 42, 54))


def paint(text, style):
    if not sys.stdout.isatty() or os.environ.get("TERM") in {None, "", "dumb"} or "NO_COLOR" in os.environ:
        return text
    foreground = PALETTE[style]
    background = PALETTE[BACKGROUND]
    if os.environ.get("COLORTERM") in {"truecolor", "24bit"}:
        fg = "38;2;" + ";".join(map(str, foreground[1:]))
        bg = "48;2;" + ";".join(map(str, background[1:]))
    elif "256color" in os.environ.get("TERM", ""):
        fg, bg = f"38;5;{foreground[0]}", f"48;5;{background[0]}"
    else:
        fg, bg = (37, 35, 35, 33, 31, 30)[style], 40
    return f"\033[{fg};{bg}m{text}\033[0m"
