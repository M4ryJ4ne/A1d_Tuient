import argparse
import os
import sqlite3
import sys

from . import __version__
from .chat import Chat
from .config import Settings, diagnose, panel
from .core import APIError, Client, CoreError
from .outbox import Outbox
from .profile import ProfileError, load_profile, profile_path
from .text import clean


def output(event, value):
    if event == "project":
        print("A1d05 ·", clean(value) if isinstance(value, str) and value else "General")
    elif event == "record":
        print(("Core: " if value["role"] != "user" else "") + clean(value["content"]))
    elif event == "older":
        for item in value:
            output("record", item)
    elif event == "notice":
        print(clean(value))
    elif event == "delta" and sys.stdout.isatty() and sys.stderr.isatty():
        print(clean(value), end="", file=sys.stderr, flush=True)
    elif event == "stream_end" and sys.stdout.isatty() and sys.stderr.isatty():
        print(file=sys.stderr)
    elif event == "reset":
        print("History reset by Core.")


def chat(session):
    print("A1d05 · /exit · /sync · /older")
    session.start()
    while True:
        try:
            message = input("a1d> " if sys.stdin.isatty() and sys.stdout.isatty() else "").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if message == "/exit":
            return 0
        if message:
            try:
                if message == "/sync":
                    session.sync()
                elif message == "/older":
                    session.older()
                else:
                    if session.send(message) is False:
                        print("Waiting for Core… /sync", file=sys.stderr)
            except APIError as error:
                if error.status in {401, 403}:
                    raise
                print(error, file=sys.stderr)
            except CoreError as error:
                print(error, file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(prog="a1d", description="A1d_Tuient — терминальный клиент A1dOS Core")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--plain", action="store_true", help="Текстовый режим")
    commands = parser.add_subparsers(dest="command")
    settings = commands.add_parser("config", help="Открыть настройки клиента")
    settings.add_argument("--check", action="store_true", help="Проверить подключение к Core")
    args = parser.parse_args()
    path = profile_path()
    if args.command == "config" and args.check:
        return diagnose(path)
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    if interactive and (args.command == "config" or not args.plain) and os.getenv("TERM") not in {None, "", "dumb"}:
        try:
            import curses
        except ImportError:
            pass
        else:
            try:
                curses.setupterm()
            except curses.error:
                pass
            else:
                try:
                    return curses.wrapper(interactive_client, path, args.command == "config")
                except KeyboardInterrupt:
                    return 130
    if args.command == "config":
        print("Interactive terminal with curses required. Use a1d config --check.", file=sys.stderr)
        return 1
    try:
        return chat(connect(path))
    except (ProfileError, CoreError) as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("Cannot open the local message queue.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def connect(path):
    profile = load_profile(path)
    if profile is None:
        raise ProfileError("Настройте подключение командой a1d config.")
    return Chat(Client(profile), output, Outbox(path.with_name("outbox.sqlite3"), profile))


def interactive_client(screen, path, configure):
    from .menu import Menu
    from .view import fullscreen, terminal_style

    with terminal_style(screen, -1) as styles:
        menu = Menu(screen, styles)

        def open_chat():
            settings = Settings(path)
            back = settings.tr("Назад", "Back")
            if not path.exists():
                menu.choose(settings.tr("Сначала проверьте соединение.", "Check the connection first."), [back])
                return 1
            menu.progress("Connecting…")
            try:
                session = connect(path)
            except (ProfileError, CoreError, OSError, sqlite3.Error) as error:
                menu.choose(settings.error(error), [back])
                return 1
            return fullscreen(screen, session, styles)

        if configure or not path.exists():
            return panel(path, menu, open_chat)
        return open_chat()


if __name__ == "__main__":
    raise SystemExit(main())
