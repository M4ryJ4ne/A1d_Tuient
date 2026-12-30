import curses
import os
from time import monotonic


class TermuxKeyboard:
    def __init__(self, screen):
        self.enabled = bool(os.getenv("TERMUX_VERSION") or
                            "/com.termux/" in os.getenv("PREFIX", ""))
        self.size = screen.getmaxyx()
        self.mask = None
        self.deadline = 0

    def release(self):
        if self.enabled and self.mask is None:
            _, self.mask = curses.mousemask(0)
            self.deadline = monotonic() + 4

    def restore(self):
        if self.mask is not None:
            curses.mousemask(self.mask)
            self.mask = None
            return True
        return False

    def expired(self):
        return self.mask is not None and monotonic() >= self.deadline and self.restore()

    def resize(self, size):
        rows, columns = self.size
        self.size = size
        if columns == size[1] and size[0] >= rows + 3:
            self.release()
        elif size != (rows, columns):
            self.restore()
