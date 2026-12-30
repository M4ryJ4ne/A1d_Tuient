import curses
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from a1d_tuient.chat import Chat
from a1d_tuient.core import CoreError
from a1d_tuient.keyboard import TermuxKeyboard
from a1d_tuient.transcript import Transcript
from a1d_tuient.update import Release
from a1d_tuient.view import View


class PatchTests(unittest.TestCase):
    def test_release_comparison(self):
        with patch("a1d_tuient.update.__version__", "0.10.0"):
            for version, marker, expected in [
                ("0.9.11", "old", "ahead"), ("0.10.1", "old", "update"),
                ("0.10.0", "old", "update"), ("0.10.0", None, "unknown"),
                ("0.10.0", "new", "current")
            ]:
                with self.subTest(version=version, marker=marker):
                    self.assertEqual(Release(version, "new", Path("."), marker).status, expected)

    def test_keyboard_restores_mouse(self):
        screen = Mock()
        screen.getmaxyx.return_value = (16, 40)
        with patch.dict(os.environ, TERMUX_VERSION="test"), patch.object(
                curses, "mousemask", return_value=(0, 123)) as mask:
            keyboard = TermuxKeyboard(screen)
            keyboard.resize((24, 40))
            keyboard.resize((16, 40))
            keyboard.release()
            with patch("a1d_tuient.keyboard.monotonic", return_value=keyboard.deadline):
                self.assertTrue(keyboard.expired())
            self.assertEqual(mask.call_args_list, [call(0), call(123)] * 2)

    def test_filtered_history(self):
        client = Mock(features={"projects.views", "history.before"})
        client.initial_state = dict(cursor=3, active_project="work", legacy_history=False)
        sync = dict(cursor=3, revision=1, active_project="work", legacy_history=False,
                    has_more=False, reset_history=False, items=[])
        entry = dict(cursor=2, content="Work", role="assistant")
        page = dict(cursor=2, items=[entry])
        client.call.side_effect = [sync, dict(projects=[dict(slug="work", name="Work")]),
                                   page, sync, page, page]
        session = Chat(client, Mock(), Mock())
        session.outbox.get.return_value = None
        session.views = True
        session.start()
        self.assertEqual(session.history.cursor, 3)
        client.call.assert_called_with("history", limit=100, view="work")
        session.sync()
        self.assertEqual(client.call.call_count, 4)
        session.page("older", before=3)
        client.call.assert_called_with("history", limit=100, view="work", before=3)
        with self.assertRaises(CoreError):
            session.page("older", before=2)

    def test_project_switch_and_status(self):
        session = Mock()
        session.client.features = {"projects.views"}
        screen = Mock()
        screen.getmaxyx.return_value = (16, 42)
        view = View(screen, session, None, None)
        info = dict(projects=[dict(slug="dev", name="Dev")])
        entry = dict(cursor=1, role="user", content="General only")
        view.apply("snapshot", (None, info, [entry]))
        view.apply("record", dict(cursor=2, role="user", content="Unrelated"))
        self.assertEqual(list(view.history.items), [1])
        view.apply("snapshot", ("dev", info, []))
        self.assertFalse(view.history.items)
        view.apply("status", "planning")
        self.assertEqual(view.stage, "Planning…")
        view.apply("complete", None)
        view.apply("ready", None)
        self.assertFalse(view.stage or view.notice)

    def test_transcript(self):
        history = Transcript()
        history.merge([dict(cursor=1, role="user", content="Hi"),
                       dict(cursor=2, role="assistant", content="## Title\n```py\nprint(1)\n```")])
        lines = [row[2] for row in history.lines(20)]
        self.assertEqual(lines.count("─" * 20), 2)
        self.assertIn("a1d", lines)
        self.assertIn("A1d05", lines)
        self.assertIn("  print(1)", lines)
        history.replace_latest([])
        self.assertEqual(history.lines(20), [])
