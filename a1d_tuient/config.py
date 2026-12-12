import json
import sys
from pathlib import Path
from subprocess import SubprocessError
import warnings
from dataclasses import replace
from getpass import GetPassWarning, getpass

from . import __version__
from .update import available, install_release, source
from .core import APIError, Client, CoreError
from .profile import Profile, ProfileError, load_profile, save_json, save_profile
from .theme import CORE, paint


def read_settings(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


class Settings:
    def __init__(self, path):
        self.path = path
        self.preferences = path.with_name("preferences.json")
        self.draft_path = path.with_name("connection-draft.json")
        self.language = read_settings(self.preferences).get("language", "ru")

    def tr(self, ru, en):
        return en if self.language == "en" else ru

    def error(self, error):
        if self.language != "en":
            return str(error)
        if isinstance(error, APIError):
            return ("Core rejected the device token." if error.status in {401, 403}
                    else f"Core API error (HTTP {error.status}).")
        text = str(error)
        for fragment, translation in (
            ("Отпечаток", "The CA fingerprint does not match."),
            ("TLS", "TLS verification failed. Check the address, CA and device clock."),
            ("публичную CA", "Core did not provide its public CA certificate."),
            ("связаться", "Could not reach Core. Check the address, port and network."),
        ):
            if fragment in text:
                return translation
        if isinstance(error, ProfileError):
            return "Invalid profile. Check the HTTPS address and port, device token and SHA-256 fingerprint."
        if isinstance(error, OSError):
            return "Could not read or save the local settings."
        return "Core returned an invalid or unsupported response."

    def check(self):
        current = load_profile(self.path) if not self.draft_path.is_file() else None
        draft = read_settings(self.draft_path)
        if self.draft_path.is_file():
            profile = Profile(**{key: draft.get(key, "") for key in ("server", "token", "ca_sha256")})
        elif current:
            profile = current
        else:
            raise ProfileError(self.tr("Сначала настройте подключение.", "Configure the connection first."))
        print(self.tr("Проверяемый адрес", "Checking address") + ": " + profile.server, flush=True)
        client = Client(profile)
        if client.initial_state is None:
            client.state()
        save_profile(self.path, client.profile)
        self.draft_path.unlink(missing_ok=True)
        return profile.server + " · " + self.tr("TLS и доступ к API Core подтверждены.", "TLS and Core API access verified.")

    def edit(self, choose):
        fields = ("server", "token", "ca_sha256")
        labels = [self.tr("HTTPS-адрес с портом", "HTTPS address and port"),
                  self.tr("Токен устройства", "Device token"),
                  self.tr("SHA-256 отпечаток CA", "CA SHA-256 fingerprint")]
        back = self.tr("Назад", "Back")
        try:
            current = load_profile(self.path)
        except ProfileError:
            current = None
        draft = read_settings(self.draft_path)
        if not draft and current:
            draft = {field: getattr(current, field) for field in fields}
        position = 0
        while True:
            options = [labels[0] + (": " + draft["server"] if draft.get("server") else ""),
                       labels[1] + (" · ••••" if draft.get("token") else ""),
                       labels[2] + (": " + draft["ca_sha256"] if draft.get("ca_sha256") else ""), back]
            position = choose(self.tr("Редактировать конфигурацию", "Edit configuration"), options, position)
            if position == 3:
                return
            prompt = paint(labels[position] + ": ", CORE)
            try:
                if position == 1:
                    with warnings.catch_warnings():
                        warnings.simplefilter("error", GetPassWarning)
                        value = getpass(prompt)
                else:
                    value = input(prompt).strip()
                if not value:
                    continue
                probe = Profile("https://localhost:443", "placeholder", "0" * 64)
                field = fields[position]
                validated = replace(probe, **{field: value})
                draft[field] = getattr(validated, field)
                save_json(self.draft_path, draft)
            except (EOFError, KeyboardInterrupt):
                continue
            except GetPassWarning:
                choose(self.tr("Для ввода токена нужен терминал.", "A terminal is required for token entry."), [back])
            except (ProfileError, OSError) as error:
                choose(self.error(error), [back])


    def update(self, choose):
        tr = self.tr
        back = tr("Назад", "Back")
        base = Path.home() / ".local/share/a1d-tuient"
        try:
            url = source(base)
            release = available(url)
            if release is None:
                choose(tr("Новых версий нет.", "No newer releases."), [back])
                return
            version = ".".join(map(str, release[0]))
            title = tr("Версия", "Version") + f" {__version__} → {version}"
            if choose(title, [tr("Обновить", "Update"), back], 1) != 0:
                return
            install_release(base, url, release)
            choose(tr("Обновлено. Перезапустите a1d.", "Updated. Restart a1d."), [back])
        except (OSError, SubprocessError, ValueError):
            choose(tr("Обновление не выполнено. Проверьте установку и доступ к GitHub.",
                      "Update failed. Check the installation and access to GitHub."), [back])


def diagnose(path):
    settings = Settings(path)
    try:
        print(settings.check())
        return 0
    except (ProfileError, CoreError, OSError) as error:
        print(settings.error(error), file=sys.stderr)
        return 1


def panel(path, open_chat):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Interactive terminal required. Use a1d config --check for diagnostics.", file=sys.stderr)
        return 1
    try:
        from .menu import choose
    except ImportError:
        print("This terminal has no curses support.", file=sys.stderr)
        return 1
    settings = Settings(path)
    try:
        language = choose("Язык / Language", ["Русский", "English", "Назад / Back"],
                          int(settings.language == "en"))
        if language == 2:
            return 0
        settings.language = ("ru", "en")[language]
        save_json(settings.preferences, {"language": settings.language})
        tr = settings.tr
        position = 0
        back = tr("Назад", "Back")
        while True:
            position = choose("A1d05", [tr("Редактировать конфигурацию", "Edit configuration"),
                                       tr("Проверить соединение", "Check connection"),
                                       tr("Обновить клиент", "Update client"), "",
                                       tr("Чат с A1d05", "Chat with A1d05"), tr("Выйти", "Exit")], position)
            if position == 0:
                settings.edit(choose)
            elif position == 1:
                try:
                    result = settings.check()
                except (ProfileError, CoreError, OSError) as error:
                    result = settings.error(error)
                choose(result, [back])
            elif position == 2:
                settings.update(choose)
            elif position == 4:
                open_chat()
            else:
                return 0
    except (EOFError, KeyboardInterrupt):
        return 0
    except OSError as error:
        print(settings.error(error), file=sys.stderr)
        return 1
