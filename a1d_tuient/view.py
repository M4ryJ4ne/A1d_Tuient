import curses
from contextlib import contextmanager
import locale
import queue
import sqlite3
import threading
import unicodedata

from .chat import clean
from .core import APIError, CoreError

from .theme import CORE, ERROR, NORMAL, NOTICE, PALETTE, USER

BASIC_COLORS = (curses.COLOR_WHITE, curses.COLOR_MAGENTA, curses.COLOR_MAGENTA,
                curses.COLOR_YELLOW, curses.COLOR_RED, curses.COLOR_BLACK)


def colors():
    if not curses.has_colors():
        return [0] * 5, []
    curses.start_color()
    saved = []
    slots = [value[0] for value in PALETTE] if curses.COLORS >= 256 else list(BASIC_COLORS)
    if curses.COLORS >= 256 and curses.can_change_color():
        for index, (_, red, green, blue) in enumerate(PALETTE):
            slot = curses.COLORS - 1 - index
            original = curses.color_content(slot)
            try:
                curses.init_color(slot, *(round(value * 1000 / 255) for value in (red, green, blue)))
            except curses.error:
                continue
            slots[index] = slot
            saved.append((slot, original))
    styles = [0] * 5
    for index, slot in enumerate(slots[:-1], 1):
        try:
            curses.init_pair(index, slot, slots[-1])
            styles[index - 1] = curses.color_pair(index)
        except curses.error:
            pass
    return styles, saved


@contextmanager
def terminal_style(screen, timeout):
    styles, saved = colors()
    _, previous_mouse = curses.mousemask(
        curses.BUTTON1_CLICKED | curses.BUTTON1_RELEASED
        | getattr(curses, "BUTTON4_PRESSED", 0) | getattr(curses, "BUTTON5_PRESSED", 0))
    try:
        screen.timeout(timeout)
        screen.bkgd(" ", styles[NORMAL])
        yield styles
    finally:
        curses.mousemask(previous_mouse)
        screen.timeout(-1)
        for slot, original in saved:
            curses.init_color(slot, *original)


def mouse_event():
    try:
        _, x, y, _, state = curses.getmouse()
    except curses.error:
        return -1, -1, 0
    return x, y, state


def clicked(state):
    return state & (curses.BUTTON1_CLICKED | curses.BUTTON1_RELEASED)


def cells(char):
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1


def wrap(text, width):
    line, used = [], 0
    for char in clean(text).expandtabs(4):
        size = cells(char)
        if char == "\n" or used + size > width:
            yield "".join(line)
            line, used = [], 0
        if char != "\n":
            line.append(char)
            used += size
    yield "".join(line)


def run_commands(session, commands, events, stopped):
    action = session.start
    args = ()
    background = False
    while not stopped.is_set():
        try:
            action(*args)
        except (CoreError, OSError, sqlite3.Error) as error:
            message = str(error) if isinstance(error, CoreError) else "Ошибка локальной очереди."
            events.put(("error", message))
            if action == session.start or isinstance(error, APIError) and error.status in {401, 403}:
                events.put(("stopped", None))
                return
        if not background:
            events.put(("ready", None))
        try:
            command = commands.get(timeout=5)
            if command is None:
                return
            action, args = command
            background = False
        except queue.Empty:
            action, args = session.sync, ()
            background = True


class View:
    def __init__(self, screen, session, events, styles):
        self.screen = screen
        self.session = session
        self.events = events
        self.commands = queue.Queue()
        self.records = []
        self.layout_width = None
        self.layout = {}
        self.actions = {}
        self.anchor = None
        self.text = ""
        self.preview = ""
        self.project = None
        self.status = ("Подключение…", NOTICE)
        self.ready = False
        self.stopped = False
        self.styles = styles

    def apply(self, event, value):
        if event == "record":
            self.records.append(value)
        elif event == "older":
            self.records[:0] = value
        elif event == "reset":
            self.records.clear()
            self.layout.clear()
            self.anchor = None
        elif event == "project":
            self.project = value
        elif event == "delta":
            self.preview = (self.preview + value)[-12000:]
        elif event == "stream_end":
            self.preview = ""
        elif event in {"notice", "status", "error"}:
            stages = {"planning": "Планирование…", "verification": "Проверка…",
                      "tool": "Вызов инструмента…", "task": "Выполняется шаг задачи…"}
            if event != "status" or value in stages:
                self.status = (stages.get(value, value), ERROR if event == "error" else NOTICE)
        elif event == "ready":
            self.ready = True
            if self.status[0] in {"Подключение…", "Ожидание Core…"}:
                self.status = ("", NOTICE)
        elif event == "stopped":
            self.stopped = True

    def rows(self, width):
        if width != self.layout_width:
            self.layout.clear()
            self.layout_width = width
        rows = []
        for record in self.records:
            style = USER if record["role"] == "user" else CORE
            cursor = record["cursor"]
            if cursor not in self.layout:
                self.layout[cursor] = [((cursor, index), line, style)
                                       for index, line in enumerate(wrap(record["content"], width))]
            rows.extend(self.layout[cursor])
        if self.preview:
            rows.extend(((None, index), line, CORE)
                        for index, line in enumerate(wrap(self.preview, width)))
        return rows

    def position(self, rows, visible):
        last = max(0, len(rows) - visible)
        if self.anchor is None:
            return last
        cursor, line = self.anchor
        for index, (key, _, _) in enumerate(rows):
            if key[0] == cursor and (key[1] >= line or index + 1 == len(rows)
                                      or rows[index + 1][0][0] != cursor):
                return min(index, last)
        return 0

    def put(self, y, text, style, width):
        line = next(wrap(text, width))
        if line:
            self.screen.addstr(y, 0, line, self.styles[style])

    def draw(self):
        height, columns = self.screen.getmaxyx()
        width = max(1, columns - 1)
        buttons = height >= 6 and width >= 24
        visible = max(0, height - (4 if buttons else 3))
        self.actions.clear()
        rows = self.rows(width)
        start = self.position(rows, visible)
        self.screen.erase()
        try:
            if height < 4 or columns < 8:
                self.put(0, "A1d05", NOTICE, width)
            else:
                project = self.project if isinstance(self.project, str) else "общий"
                self.put(0, f"A1d05 · {project}", NOTICE, width)
                for y, (_, line, style) in enumerate(rows[start:start + visible], 1):
                    self.put(y, line, style, width)
                if buttons:
                    row = height - 3
                    self.put(row, "[Отправить]  [Назад]", NOTICE, width)
                    self.actions[row] = ((range(0, 11), "\n"), (range(13, 20), "exit"))
                status, style = self.status
                self.put(height - 2, status or "PgUp/PgDn · /exit", style, width)
                tail = list(wrap(self.text, width - 5))[-1]
                self.put(height - 1, "a1d> " + tail, NORMAL, width)
            self.screen.refresh()
        except curses.error:
            pass
        return rows, start, visible

    def schedule(self, action, *args):
        if self.ready and not self.stopped:
            self.ready = False
            self.commands.put((action, args))

    def control(self, key, rows, start, visible):
        if key == curses.KEY_MOUSE:
            x, y, state = mouse_event()
            if clicked(state):
                for columns, action in self.actions.get(y, ()):
                    if x in columns:
                        if action == "exit":
                            return False
                        key = action
                        break
            elif state & getattr(curses, "BUTTON4_PRESSED", 0):
                key = curses.KEY_UP
            elif state & getattr(curses, "BUTTON5_PRESSED", 0):
                key = curses.KEY_DOWN
        if key in ("\n", "\r", curses.KEY_ENTER):
            message = self.text.strip()
            if message == "/exit":
                return False
            if self.ready and message:
                self.text = ""
                if message == "/older":
                    if rows:
                        self.anchor = rows[start][0]
                    self.schedule(self.session.older)
                elif message == "/sync":
                    self.schedule(self.session.sync)
                else:
                    self.anchor = None
                    self.status = ("Ожидание Core…", NOTICE)
                    self.schedule(self.session.send, message)
        elif key in ("\b", "\x7f", curses.KEY_BACKSPACE):
            self.text = self.text[:-1]
        elif key in (curses.KEY_UP, curses.KEY_PPAGE, curses.KEY_DOWN, curses.KEY_NPAGE,
                     curses.KEY_HOME, curses.KEY_END):
            last = max(0, len(rows) - visible)
            shift = {curses.KEY_UP: -1, curses.KEY_PPAGE: -max(1, visible - 1),
                     curses.KEY_DOWN: 1, curses.KEY_NPAGE: max(1, visible - 1)}
            target = {curses.KEY_HOME: 0, curses.KEY_END: last}.get(key, start + shift.get(key, 0))
            target = min(last, max(0, target))
            self.anchor = rows[target][0] if rows and target < last else None
            if rows and start == 0 and key in (curses.KEY_UP, curses.KEY_PPAGE):
                self.anchor = rows[0][0]
                self.schedule(self.session.older)
        elif key == "\x04" and not self.text:
            return False
        elif isinstance(key, str) and key.isprintable():
            self.text += key
        return True

    def run(self):
        stopped = threading.Event()
        threading.Thread(target=run_commands, args=(self.session, self.commands, self.events, stopped),
                         daemon=True).start()
        try:
            dirty = True
            while True:
                while not self.events.empty():
                    self.apply(*self.events.get_nowait())
                    dirty = True
                if dirty:
                    rows, start, visible = self.draw()
                    dirty = False
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    continue
                if not self.control(key, rows, start, visible):
                    return 0
                dirty = True
        finally:
            stopped.set()
            self.commands.put(None)


def fullscreen(session):
    locale.setlocale(locale.LC_ALL, "")
    events = queue.Queue()
    session.output = lambda event, value: events.put((event, value))
    def display(screen):
        with terminal_style(screen, 100) as styles:
            return View(screen, session, events, styles).run()

    return curses.wrapper(display)
