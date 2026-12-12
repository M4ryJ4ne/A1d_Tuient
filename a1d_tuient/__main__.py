import argparse
import os
import sqlite3
import sys

from . import __version__
from .chat import Chat, clean
from .config import diagnose, panel
from .core import APIError, Client, CoreError
from .outbox import Outbox
from .profile import ProfileError, load_profile, profile_path


def output(event, value):
    if event == "project":
        print("A1d05 ·", clean(value) if isinstance(value, str) and value else "общий")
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
        print("История обновлена сервером.")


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
                    session.send(message)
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
    if args.command == "config":
        return diagnose(path) if args.check else panel(path, lambda: run_chat(path, args.plain))
    if sys.stdin.isatty() and not path.exists():
        try:
            if input("Настроить Core сейчас? [y/N] ").strip().lower() in {"y", "yes", "д", "да"}:
                result = panel(path, lambda: run_chat(path, args.plain))
                if result:
                    return result
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
    return run_chat(path, args.plain)


def run_chat(path, plain):
    try:
        profile = load_profile(path)
        if profile is None:
            print("Настройте подключение командой a1d config.", file=sys.stderr)
            return 1
        session = Chat(Client(profile), output, Outbox(path.with_name("outbox.sqlite3"), profile))
        if (not plain and sys.stdin.isatty() and sys.stdout.isatty()
                and os.environ.get("TERM") not in {None, "", "dumb"}):
            try:
                import curses
                from .view import fullscreen
            except ImportError:
                pass
            else:
                try:
                    curses.setupterm()
                except curses.error:
                    pass
                else:
                    return fullscreen(session)
        return chat(session)
    except (ProfileError, CoreError) as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("Не удалось открыть или записать локальную очередь отправок.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
