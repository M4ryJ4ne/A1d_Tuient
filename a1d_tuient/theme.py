import curses
from contextlib import suppress

from .text import clean, clip

_COLORS = {
    "background": (236, "#282A36"),
    "normal": (255, "#F8F8F2"),
    "core": (141, "#BD93F9"),
    "user": (212, "#FF79C6"),
    "link": (117, "#8BE9FD"),
    "notice": (215, "#FFB86C"),
    "code": (84, "#50FA7B"),
    "error": (203, "#FF5555"),
    "yellow": (228, "#F1FA8C"),
}


class Dracula:
    def __init__(self):
        self.attrs = {"core": curses.A_BOLD, "error": curses.A_BOLD}
        self.restore = {}
        if not curses.has_colors():
            return
        curses.start_color()
        basic = (
            curses.COLOR_BLACK,
            curses.COLOR_WHITE,
            curses.COLOR_MAGENTA,
            curses.COLOR_MAGENTA,
            curses.COLOR_CYAN,
            curses.COLOR_YELLOW,
            curses.COLOR_GREEN,
            curses.COLOR_RED,
            curses.COLOR_YELLOW,
        )
        palette = {}
        for index, (name, (approximate, color)) in enumerate(_COLORS.items()):
            slot = approximate if curses.COLORS >= 256 else basic[index]
            if curses.COLORS >= 256 and curses.can_change_color():
                candidate = 240 + index
                try:
                    original = curses.color_content(candidate)
                    rgb = tuple(round(int(color[i : i + 2], 16) * 1000 / 255) for i in (1, 3, 5))
                    curses.init_color(candidate, *rgb)
                    self.restore[candidate] = original
                    slot = candidate
                except curses.error:
                    pass
            palette[name] = slot
        for index, name in enumerate(tuple(_COLORS)[1:], 1):
            try:
                curses.init_pair(index, palette[name], palette["background"])
                self.attrs[name] = curses.color_pair(index) | self.attrs.get(name, 0)
            except curses.error:
                continue

    def attr(self, style):
        return self.attrs.get(style, self.attrs.get("normal", 0))

    def close(self):
        for slot, rgb in self.restore.items():
            try:
                curses.init_color(slot, *rgb)
            except curses.error:
                continue


ENTER = ("\n", "\r", curses.KEY_ENTER)


def paint(screen, theme, y, text, style="normal", selected=False, *, x=0):
    height, columns = screen.getmaxyx()
    if not 0 <= y < height or not 0 <= x < columns - 1:
        return
    attr = theme.attr(style)
    if selected:
        attr |= curses.A_BOLD | curses.A_REVERSE
    line = clean(text).replace("\n", " ").expandtabs(4)
    with suppress(curses.error):
        screen.addstr(y, x, clip(line, columns - 1 - x), attr)
