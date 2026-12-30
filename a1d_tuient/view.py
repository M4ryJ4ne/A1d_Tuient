import curses
import queue
import sqlite3
import threading
from contextlib import contextmanager

from .core import APIError, CoreError
from .keyboard import TermuxKeyboard
from .sidebar import Sidebar
from .text import cells, clean, width
from .theme import Dracula, ENTER, paint
from .transcript import Transcript


@contextmanager
def terminal_style(screen, timeout):
    styles = Dracula()
    _, previous_mouse = curses.mousemask(
        curses.BUTTON1_CLICKED | curses.BUTTON1_RELEASED
        | getattr(curses, "BUTTON4_PRESSED", 0) | getattr(curses, "BUTTON5_PRESSED", 0))
    try:
        screen.timeout(timeout)
        screen.bkgd(" ", styles.attr("normal"))
        yield styles
    finally:
        curses.mousemask(previous_mouse)
        screen.timeout(-1)
        styles.close()


def mouse_event():
    try:
        _, x, y, _, state = curses.getmouse()
    except curses.error:
        return -1, -1, 0
    return x, y, state


def clicked(state):
    return state & (curses.BUTTON1_CLICKED | curses.BUTTON1_RELEASED)


def wrap(text, columns):
    line, used = [], 0
    for char in clean(text).expandtabs(4):
        size = cells(char)
        if char == "\n" or used + size > columns:
            yield "".join(line)
            line, used = [], 0
        if char != "\n":
            line.append(char)
            used += size
    yield "".join(line)


def run_commands(session, commands, events, stopped):
    action = session.start
    args, kwargs = (), {}
    background = False
    waiting = False
    while not stopped.is_set():
        try:
            pending = action(*args, **kwargs) is False
            if background:
                events.put(("connected", None))
        except (CoreError, OSError, sqlite3.Error) as error:
            pending = False
            message = str(error) if isinstance(error, CoreError) else "Local message queue error."
            events.put(("error", message))
            if action == session.start or isinstance(error, APIError) and error.status in {401, 403}:
                events.put(("stopped", None))
                return
        if pending:
            events.put(("pending", None))
        elif not background or waiting:
            events.put(("ready", None))
        waiting = pending
        try:
            command = commands.get(timeout=5)
            if command is None:
                return
            action, args, kwargs = command
            background = False
        except queue.Empty:
            action, args, kwargs = session.sync, (), {}
            background = True


class View(Sidebar):
    def __init__(self, screen, session, events, styles):
        self.screen = screen
        self.session = session
        self.events = events
        self.styles = styles
        self.commands = queue.Queue()
        self.keyboard = TermuxKeyboard(screen)
        self.init_sidebar()
        self.history = Transcript()
        self.incoming = []
        self.actions = []
        self.project = None
        self.input = ""
        self.position = self.offset = 0
        self.ready = self.stopped = self.error = False
        self.more = "history.before" in session.client.features
        self.stage = "Connecting…"
        self.notice = ""

    def apply(self, event, value):
        history = self.history
        if event == "snapshot":
            slug, info, entries = value
            self.projects = info["projects"]
            self.pinned = info.get("pinned")
            self.modules = info.get("modules", [])
            self.task_count = info.get("tasks", 0)
            if slug != self.project:
                history.reset()
                self.card = None
            self.project = slug
            if not self.focus:
                self.selected = next((i for i, pair in enumerate(self.options()) if pair[0] == slug), 0)
            history.replace_latest(entries)
            history.preview = []
            if (slug and history.pending and len(self.incoming) == 2
                    and self.incoming[0]["content"] == history.pending
                    and self.incoming[-1]["role"] == "assistant"
                    and self.incoming[-1]["cursor"] not in history.items):
                history.preview = self.incoming
            self.incoming = []
            if len(history.items) <= 100:
                self.more = len(entries) == 100 and "history.before" in self.session.client.features
        elif event == "card":
            if value[0] == self.project:
                self.card, self.tab = value[1], 0
                self.render_card()
        elif event == "record":
            if self.views:
                self.incoming = (self.incoming + [value])[-2:]
            else:
                history.merge([value])
        elif event == "older":
            history.merge(value, older=True)
            self.more = len(value) == 100
        elif event in ("latest", "newer"):
            if event == "latest":
                history.reset()
            history.merge(value, newer=True)
            history.detached = event == "newer" and len(value) == 100
            self.more = "history.before" in self.session.client.features
            if not history.detached and not value:
                history.follow = True
        elif event == "reset":
            history.reset()
            self.incoming = []
            self.more = "history.before" in self.session.client.features
        elif event == "project" and not self.views:
            self.project = value
        elif event == "delta":
            history.draft = (history.draft + value)[-12000:]
        elif event == "stream_end":
            history.draft = ""
        elif event == "status":
            stages = {"planning": "Planning…", "verification": "Checking…",
                      "tool": "Running tool…", "task": "Running task…"}
            self.stage = stages.get(value, self.stage)
        elif event == "pending":
            self.stage = "Waiting for Core…"
            self.ready = False
        elif event in ("complete", "ready"):
            history.pending, history.draft = None, ""
            self.stage = ""
            if event == "complete":
                self.notice, self.error = "", False
            else:
                self.ready = True
        elif event in ("notice", "error"):
            self.stage = ""
            self.notice, self.error = value, event == "error"
        elif event == "connected" and self.error:
            self.notice, self.error = "", False
        elif event == "stopped":
            self.stopped = True

    def schedule(self, action, *args, **kwargs):
        if self.ready and not self.stopped:
            self.ready = False
            self.notice, self.error = "", False
            self.commands.put((action, args, kwargs))

    def draw(self):
        screen, theme = self.screen, self.styles
        height, columns = screen.getmaxyx()
        screen.erase()
        self.actions = []
        self.sidebar = 0
        if height < 6 or columns < 16:
            paint(screen, theme, 0, "Enlarge the terminal window", "notice")
            screen.refresh()
            return [], 1
        page = height - 4
        left = self.sidebar = self.draw_side(screen, theme, height, columns)
        history = self.card_page if self.card else self.history
        rows = history.lines(columns - left - 1)
        top = history.top(rows, page)
        name = next((p["name"] for p in self.projects if p["slug"] == self.project),
                    self.project or "General")
        state = "Offline" if self.stopped or self.error else "Online"
        if self.stage == "Connecting…":
            state = self.stage
        paint(screen, theme, 0, f"A1d05  ·  {name}  ·  {state}", "core", x=left)
        for y, (_, _, line, style) in enumerate(rows[top:top + page], 1):
            paint(screen, theme, y, line, style, x=left)

        buttons = [("Send", "\n"), ("Back", "\x1b")]
        controls = "/exit  PgUp/Dn  End Latest"
        if self.views:
            buttons.append(("Projects", "\t"))
            controls = "/exit  PgUp/Dn  Tab Projects  F2 Hide  F3/4 Pan  F5 Card  F6 Fold  F7 Copy"
        if self.focus:
            buttons = [("Open", "\n"), ("Back", "\x1b"), ("↑", curses.KEY_UP), ("↓", curses.KEY_DOWN)]
            controls = "↑/↓ Select  ·  Enter Open  ·  Esc Input"
        if self.creating:
            buttons = [("Create", "\n"), ("Back", "\x1b")]
        if self.card:
            buttons = [("←", curses.KEY_LEFT), ("→", curses.KEY_RIGHT), ("Back", "\x1b")]
            controls = "←/→ Section  ·  PgUp/PgDn Scroll  ·  Esc Chat"
        x = 0
        for label, key in buttons:
            button = "[" + label + "]"
            if x + len(button) >= columns:
                break
            self.actions.append((range(x, x + len(button)), key))
            paint(screen, theme, height - 3, button, "notice", x=x)
            x += len(button) + 2
        status = self.notice or self.stage
        if self.keyboard.mask is not None:
            status = "Tap again for keyboard"
        elif not status and self.history.preview:
            status = "Latest reply saved in General"
        elif not status and not history.follow and not self.card:
            status = "History · End Latest"
        if not status and x + 5 < columns:
            paint(screen, theme, height - 3, "Ready", "notice", x=x)
        paint(screen, theme, height - 2, status or controls, "error" if self.error else "notice")
        offset = self.position
        used = 0
        for char in reversed(self.input[:self.position]):
            used += cells(char)
            if used > columns - 7:
                break
            offset -= 1
        self.offset = offset
        paint(screen, theme, height - 1, "a1d › " + self.input[offset:], "user")
        screen.move(height - 1, 6 + width(self.input[offset:self.position]))
        screen.refresh()
        return rows, page

    def mouse_key(self):
        x, y, state = mouse_event()
        height, _ = self.screen.getmaxyx()
        if clicked(state):
            if y == height - 1:
                self.focus = False
                self.card = None
                self.keyboard.release()
                if x < 6:
                    return None
                self.position = self.offset
                column = 6
                for char in self.input[self.offset:]:
                    column += cells(char)
                    if column > x:
                        break
                    self.position += 1
            elif y == height - 3:
                return next((key for span, key in self.actions if x in span), None)
            elif x < self.sidebar and y in self.hit and not self.creating:
                self.selected = self.hit[y]
                self.open_selection()
            elif y == 0 and self.views and not self.creating:
                return "\t"
        elif state & getattr(curses, "BUTTON4_PRESSED", 0):
            return curses.KEY_UP
        elif state & getattr(curses, "BUTTON5_PRESSED", 0):
            return curses.KEY_DOWN
        return None

    def older(self):
        if self.more and self.history.items:
            self.schedule(self.session.page, "older", before=min(self.history.items))
        else:
            self.notice = "Start of history."

    def control(self, key, rows, page):
        if key == curses.KEY_RESIZE:
            self.keyboard.resize(self.screen.getmaxyx())
            return True
        self.keyboard.restore()
        if key == curses.KEY_MOUSE:
            key = self.mouse_key()
            if key is None:
                return True
        if self.sidebar_key(key, rows, page):
            return True
        if key in ("\x1b", "\x04", "\x03"):
            return False
        amount = {
            curses.KEY_PPAGE: -max(1, page - 1), curses.KEY_NPAGE: max(1, page - 1),
            curses.KEY_UP: -1, curses.KEY_DOWN: 1,
        }.get(key)
        if amount is not None:
            at_top = self.history.scroll(rows, page, amount)
            if amount > 0 and self.history.follow and self.history.detached and self.ready:
                self.history.follow = False
                self.schedule(self.session.page, "newer", after=max(self.history.items))
            if amount < 0 and at_top and self.more and self.ready:
                self.older()
        elif key == curses.KEY_END:
            self.history.follow = True
            self.position = len(self.input)
            if self.history.detached:
                self.schedule(self.session.page, "latest")
        elif key == curses.KEY_LEFT:
            self.position = max(0, self.position - 1)
        elif key == curses.KEY_RIGHT:
            self.position = min(len(self.input), self.position + 1)
        elif key == curses.KEY_HOME:
            self.position = 0
        elif key in ("\b", "\x7f", curses.KEY_BACKSPACE) and self.position:
            self.input = self.input[: self.position - 1] + self.input[self.position :]
            self.position -= 1
        elif key == curses.KEY_DC:
            self.input = self.input[: self.position] + self.input[self.position + 1 :]
        elif key == "\x15":
            self.input, self.position = "", 0
        elif key in ENTER:
            text = self.input.strip()
            if text == "/exit":
                return False
            if text and self.ready:
                self.input, self.position = "", 0
                if self.creating:
                    self.creating = False
                    self.project_edit(action="create", name=text)
                elif text == "/sync":
                    self.schedule(self.session.sync)
                elif text == "/older":
                    if rows:
                        self.history.anchor = rows[self.history.top(rows, page)][:2]
                        self.history.follow = False
                    self.older()
                elif not self.local_command(text):
                    self.history.preview = []
                    self.history.pending, self.history.draft = text, ""
                    self.history.follow = True
                    self.stage = "Sending…"
                    self.schedule(self.session.send, text, latest=self.history.detached)
        elif isinstance(key, str) and key.isprintable() and len(self.input) < 32000:
            self.input = self.input[:self.position] + key + self.input[self.position:]
            self.position += 1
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
                if self.keyboard.expired() or dirty:
                    try:
                        rows, page = self.draw()
                    except curses.error:
                        rows, page = [], 1
                    dirty = False
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    continue
                if not self.control(key, rows, page):
                    return 0
                dirty = True
        finally:
            self.keyboard.restore()
            stopped.set()
            self.commands.put(None)


def fullscreen(screen, session, styles):
    events = queue.Queue()
    session.output = lambda event, value: events.put((event, value))
    screen.timeout(100)
    try:
        return View(screen, session, events, styles).run()
    finally:
        screen.timeout(-1)
