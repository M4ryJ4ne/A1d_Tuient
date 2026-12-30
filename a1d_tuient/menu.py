import curses

from .theme import CORE, NORMAL, NOTICE, USER
from .view import clicked, mouse_event, wrap


class Menu:
    def __init__(self, screen, styles):
        self.screen = screen
        self.styles = styles
        self.english = False

    def put(self, row, text, style, active=False):
        height, width = self.screen.getmaxyx()
        if not text or row >= height or width < 3:
            return
        attribute = self.styles[style] | (curses.A_REVERSE if active else 0)
        try:
            self.screen.addstr(row, 0, next(wrap(text, width - 1)), attribute)
        except curses.error:
            pass

    def heading(self, title, reserved):
        self.screen.erase()
        height, width = self.screen.getmaxyx()
        lines = list(wrap(title, max(1, width - 1)))[:max(0, height - reserved)]
        for row, line in enumerate(lines):
            self.put(row, line, CORE)
        return len(lines)

    def progress(self, message):
        self.heading(message, 0)
        self.screen.refresh()

    def choose(self, title, options, selected=0, *, escape=0):
        choices = [index for index, label in enumerate(options) if label]
        while True:
            height, width = self.screen.getmaxyx()
            footer = height >= 7
            start = self.heading(title, 2 + footer) + 1
            visible = max(1, height - start - footer)
            offset = max(0, selected - visible + 1)
            targets = {}
            for row, index in enumerate(range(offset, min(offset + visible, len(options))), start):
                if options[index] and width >= 3 and row < height:
                    targets[row] = index
                    active = index == selected
                    self.put(row, options[index], USER if active else NORMAL, active)
            if footer:
                hint = "↑↓ · Enter · Tap" if self.english else "↑↓ · Enter · Касание"
                self.put(height - 1, hint, NOTICE)
            self.screen.refresh()
            key = self.screen.get_wch()
            if key in ("\n", "\r", curses.KEY_ENTER):
                return selected
            if key == "\x1b":
                return escape
            if key == curses.KEY_MOUSE:
                x, y, state = mouse_event()
                if clicked(state) and 0 <= x < width - 1 and y in targets:
                    return targets[y]
                if state & getattr(curses, "BUTTON4_PRESSED", 0):
                    key = curses.KEY_UP
                elif state & getattr(curses, "BUTTON5_PRESSED", 0):
                    key = curses.KEY_DOWN
            if key in (curses.KEY_UP, curses.KEY_DOWN):
                step = -1 if key == curses.KEY_UP else 1
                selected = choices[(choices.index(selected) + step) % len(choices)]

    def field(self, title):
        back, save = ("[Back]", "[Save]") if self.english else ("[Назад]", "[Сохранить]")
        text = ""
        cursor = 0
        while True:
            height, columns = self.screen.getmaxyx()
            width = max(1, columns - 1)
            start = self.heading(title, 4)
            self.put(start, back, NOTICE)
            self.put(height - 1, save, USER)
            room = max(1, height - start - 2)
            lines = list(wrap(text + " ", width))
            line, column = divmod(cursor, width)
            offset = max(0, line - room + 1)
            for row, content in enumerate(lines[offset:offset + room], start + 1):
                self.put(row, content, NORMAL)
            try:
                self.screen.move(min(height - 1, start + 1 + line - offset), column)
            except curses.error:
                pass
            self.screen.refresh()
            key = self.screen.get_wch()
            if key == curses.KEY_MOUSE:
                x, y, state = mouse_event()
                if not clicked(state):
                    continue
                if y == start and 0 <= x < len(back):
                    return ""
                if y == height - 1 and 0 <= x < len(save):
                    return text.strip()
                if start < y < height - 1:
                    cursor = min(len(text), (offset + y - start - 1) * width + x)
            elif key in ("\x1b", "\x04"):
                return ""
            elif key in ("\n", "\r", curses.KEY_ENTER):
                return text.strip()
            elif key in ("\b", "\x7f", curses.KEY_BACKSPACE) and cursor:
                text = text[:cursor - 1] + text[cursor:]
                cursor -= 1
            elif key == curses.KEY_DC:
                text = text[:cursor] + text[cursor + 1:]
            elif key == curses.KEY_LEFT:
                cursor = max(0, cursor - 1)
            elif key == curses.KEY_RIGHT:
                cursor = min(len(text), cursor + 1)
            elif key == curses.KEY_HOME:
                cursor = 0
            elif key == curses.KEY_END:
                cursor = len(text)
            elif isinstance(key, str) and key.isprintable():
                text = text[:cursor] + key + text[cursor:]
                cursor += 1
