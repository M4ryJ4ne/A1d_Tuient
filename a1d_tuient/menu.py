import curses

from .view import clicked, mouse_event, terminal_style, wrap
from .theme import CORE, NORMAL, USER


def choose(title, options, selected=0):
    return curses.wrapper(draw, title, options, selected)


def draw(screen, title, options, selected):
    choices = [index for index, label in enumerate(options) if label]
    with terminal_style(screen, -1) as styles:
        while True:
            screen.erase()
            height, width = screen.getmaxyx()
            heading = list(wrap(title, max(1, width - 1)))[:max(0, height - 2)]
            start = len(heading) + 1
            visible = max(1, height - start)
            offset = max(0, selected - visible + 1)
            lines = [(row, line, CORE, 0) for row, line in enumerate(heading)]
            for index in range(offset, min(offset + visible, len(options))):
                active = index == selected
                lines.append((index - offset + start, options[index], USER if active else NORMAL,
                              curses.A_REVERSE if active else 0))
            for row, text, style, attribute in lines:
                if text and row < height and width > 2:
                    try:
                        screen.addstr(row, 0, next(wrap(text, width - 1)), styles[style] | attribute)
                    except curses.error:
                        pass
            screen.refresh()
            key = screen.get_wch()
            if key in ("\n", "\r", curses.KEY_ENTER):
                return selected
            if key == "\x1b":
                return choices[-1]
            if key == curses.KEY_MOUSE:
                x, y, state = mouse_event()
                index = y - start + offset
                if clicked(state) and 0 <= x < width - 1 and start <= y < height and index in choices:
                    return index
                if state & getattr(curses, "BUTTON4_PRESSED", 0):
                    key = curses.KEY_UP
                elif state & getattr(curses, "BUTTON5_PRESSED", 0):
                    key = curses.KEY_DOWN
            if key in (curses.KEY_UP, curses.KEY_DOWN):
                step = -1 if key == curses.KEY_UP else 1
                selected = choices[(choices.index(selected) + step) % len(choices)]
