import base64
import curses
import sys

from .theme import ENTER, paint
from .text import clean, clip, width
from .transcript import Transcript


class Sidebar:
    def init_sidebar(self):
        self.views = "projects.views" in self.session.client.features
        self.projects = []
        self.pinned = None
        self.task_count = 0
        self.modules = []
        self.session.views = self.views
        self.focus = self.hidden = self.creating = False
        self.selected = 0
        self.hit = {}
        self.sidebar = 0
        self.card = None
        self.tab = 0
        self.card_page = Transcript()

    def options(self):
        return (
            [(None, "General")] + [(p["slug"], p["name"]) for p in self.projects] + [("+", "+ New project")]
        )

    def draw_side(self, screen, theme, height, columns):
        self.hit = {}
        if not self.views or (not self.focus and (self.hidden or columns < 60)):
            return 0
        size = min(25, columns // 3 if columns >= 60 else max(10, columns // 2))

        def label(y, text, style="normal", selected=False):
            text = clip(clean(text).replace("\n", " ").expandtabs(4), size - 2)
            paint(screen, theme, y, text + " " * (size - 1 - width(text)) + "│", style, selected)

        label(0, "A1d05", "core")
        label(1, "PROJECTS", "notice")
        options = self.options()
        bottom = height - 3
        if height >= 13:
            bottom -= 2
            label(bottom, "Tasks    " + str(self.task_count), "notice")
            label(bottom + 1, "Modules  " + str(len(self.modules)), "notice")
        count = max(1, bottom - 2)
        self.selected = min(len(options) - 1, self.selected)
        start = max(0, self.selected - count + 1)
        for y in range(2, bottom):
            idx = start + y - 2
            if idx >= len(options):
                label(y, "")
                continue
            slug, name = options[idx]
            mark = "◆ " if slug and slug == self.pinned else "● " if self.project == slug else "  "
            self.hit[y] = idx
            label(
                y,
                mark + name,
                "link" if self.project == slug else "normal",
                self.focus and self.selected == idx,
            )
        return size

    def open_selection(self):
        if not self.ready:
            return
        slug, _ = self.options()[self.selected]
        self.focus = False
        self.card = None
        if slug == "+":
            if self.input:
                self.notice = "Finish the current draft first."
                return
            self.creating = True
            self.notice = "New project · Enter name  ·  Esc Cancel"
        elif slug == self.project and slug:
            self.schedule(self.session.card, slug)
        else:
            self.project_edit(action="select", project=slug)

    def project_edit(self, **body):
        self.schedule(self.session.edit_project, body)

    def render_card(self):
        self.card_page = Transcript()
        section = list(self.card)[self.tab]
        entries = self.card[section]
        items = []
        for item in entries:
            if isinstance(item, dict):
                items.append("\n".join(f"- {k} · {v}" for k, v in item.items() if v is not None))
            elif item:
                items.append(str(item))
        title = f"# {section.title()}   {self.tab + 1}/{len(self.card)}"
        self.card_page.follow = False
        self.card_page.merge(
            [dict(cursor=1, role="assistant", content=title + "\n\n" + ("\n\n".join(items) or "No entries"))]
        )

    def copy_message(self, identity=None):
        history = self.history
        items = history.items | {r["cursor"]: r for r in history.preview}
        if not items:
            return
        if identity is None:
            identity = max(items) if history.follow else (history.anchor or (None,))[0]
        if identity not in items:
            self.notice = "Message not loaded"
            return
        text = items[identity]["content"]
        data = base64.b64encode(text.encode()).decode("ascii")
        sys.stdout.write("\033]52;c;" + data + "\a")
        sys.stdout.flush()
        self.notice = "Clipboard request sent · terminal must support OSC 52"

    def local_command(self, text):
        parts = text.split()
        action = parts[0].lower()
        if action == "/copy":
            if len(parts) == 1:
                self.copy_message()
            elif len(parts) == 2 and parts[1].isascii() and parts[1].isdigit() and len(parts[1]) <= 19:
                self.copy_message(int(parts[1]))
            else:
                self.notice = "Use /copy or /copy ID"
            return True
        if not self.views:
            return False
        if action in {"/pin", "/unpin"}:
            if self.project:
                self.project_edit(action=action[1:], project=self.project)
            else:
                self.notice = "Select a project first"
            return True
        if action not in {"/link", "/move", "/unlink"}:
            return False
        if (
            len(parts) != 3
            or not parts[1].isascii()
            or not parts[1].isdigit()
            or len(parts[1]) > 19
            or (action == "/move" and not self.project)
        ):
            self.notice = "Use " + action + " ID project-slug · move from current project"
            return True
        self.project_edit(action=action[1:], project=parts[2], source=self.project, message_id=int(parts[1]))
        return True

    def sidebar_key(self, key, rows, page):
        if self.card:
            if key in ("\x1b", *ENTER):
                self.card = None
            elif key in (curses.KEY_LEFT, curses.KEY_RIGHT, "\t"):
                self.tab = (self.tab + (-1 if key == curses.KEY_LEFT else 1)) % len(self.card)
                self.render_card()
            elif key in (curses.KEY_NPAGE, curses.KEY_PPAGE, curses.KEY_UP, curses.KEY_DOWN):
                self.card_page.scroll(
                    rows,
                    page,
                    {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page}[
                        key
                    ],
                )
            return True
        if key == "\x1b" and (self.creating or self.focus):
            if self.creating:
                self.input, self.position = "", 0
            self.focus = self.creating = False
            self.notice = ""
            return True
        if key in (curses.KEY_F3, curses.KEY_F4):
            self.history.offset = max(
                0, min(64000, self.history.offset + (12 if key == curses.KEY_F4 else -12))
            )
            self.notice = "Horizontal offset · " + str(self.history.offset)
            return True
        if key == curses.KEY_F6:
            self.history.fold = not self.history.fold
            return True
        if key == curses.KEY_F7:
            self.copy_message()
            return True
        if not self.views or self.creating:
            return False
        if key == curses.KEY_F2:
            self.hidden = not self.hidden
            self.focus = False
            return True
        if key == curses.KEY_F5 and self.project:
            self.schedule(self.session.card, self.project)
            return True
        if key == "\t":
            self.focus = not self.focus
            return True
        if key in (curses.KEY_SR, curses.KEY_SF) or self.focus and key in (curses.KEY_UP, curses.KEY_DOWN):
            self.focus = True
            self.selected = (self.selected + (-1 if key in (curses.KEY_SR, curses.KEY_UP) else 1)) % len(
                self.options()
            )
            return True
        if self.focus and key in ENTER:
            self.open_selection()
            return True
        if isinstance(key, str) and key.isprintable():
            self.focus = False
        return False
