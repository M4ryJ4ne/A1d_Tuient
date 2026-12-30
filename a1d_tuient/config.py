import json
import sys
from pathlib import Path
from subprocess import SubprocessError

from . import __version__
from .update import active_launcher, available, install_release
from .core import APIError, Client, CoreError
from .profile import VALIDATORS, Profile, ProfileError, load_profile, save_json, save_profile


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
        self.addresses_path = path.with_name("saved-addresses.json")
        self.language = read_settings(self.preferences).get("language", "ru")

    def tr(self, ru, en):
        return en if self.language == "en" else ru

    def error(self, error):
        if self.language != "en":
            return str(error)
        if isinstance(error, APIError):
            return ("Core rejected the device token." if error.status in {401, 403}
                    else f"Core API error (HTTP {error.status}).")
        if isinstance(error, CoreError):
            return {
                "fingerprint": "The CA fingerprint does not match.",
                "tls": "TLS verification failed. Check the address, CA and device clock.",
                "ca_download": "Core did not provide its public CA certificate.",
                "network": "Could not reach Core. Check the address, port and network.",
            }.get(error.code, "Core returned an invalid or unsupported response.")
        if isinstance(error, ProfileError):
            return "Invalid profile. Check the HTTPS address and port, device token and SHA-256 fingerprint."
        if isinstance(error, OSError):
            return "Could not read or save the local settings."
        return "Core returned an invalid or unsupported response."

    def check(self, progress=print):
        editing = self.draft_path.is_file()
        if editing:
            draft = read_settings(self.draft_path)
            profile = Profile(**{key: draft.get(key, "") for key in ("server", "token", "ca_sha256")})
        else:
            profile = load_profile(self.path)
            if profile is None:
                raise ProfileError(self.tr("Сначала настройте подключение.", "Configure the connection first."))
        label = (self.tr("Черновик", "Draft") if editing
                 else self.tr("Рабочий профиль", "Active profile"))
        progress(f"{label}: {profile.server}")
        client = Client(profile)
        if client.initial_state is None:
            client.state()
        if editing or profile != client.profile:
            save_profile(self.path, client.profile)
        if editing and read_settings(self.draft_path) == draft:
            self.draft_path.unlink(missing_ok=True)
        return profile.server + " · " + self.tr("TLS и доступ к API Core подтверждены.", "TLS and Core API access verified.")

    def edit_address(self, menu, draft):
        choose = menu.choose
        tr = self.tr
        back = tr("Назад", "Back")
        title = tr("Адрес Core", "Core address")
        addresses = read_settings(self.addresses_path).get("addresses", [])
        if not isinstance(addresses, list):
            addresses = []
        valid = []
        for value in addresses:
            try:
                address = VALIDATORS["server"](value)
            except ProfileError:
                continue
            if address not in valid:
                valid.append(address)
        while True:
            action = choose(title, [back, tr("Черновики", "Saved addresses"),
                                    tr("Новый адрес", "New address")])
            if action == 0:
                return
            if action == 1:
                index = choose(tr("Черновики", "Saved addresses"), [back, *valid])
                if index == 0:
                    continue
                address = valid[index - 1]
                action = choose(address, [back, tr("Выбрать", "Select"), tr("Удалить", "Delete")])
                if action == 2:
                    del valid[index - 1]
                    save_json(self.addresses_path, {"addresses": valid})
                    continue
                if action != 1:
                    continue
            else:
                try:
                    value = menu.field(title)
                except (EOFError, KeyboardInterrupt):
                    continue
                if not value:
                    continue
                address = VALIDATORS["server"](value)
                save = choose(tr("Сохранить в черновики?", "Save to saved addresses?"),
                              [back, tr("Да", "Yes"), tr("Нет", "No")])
                if save == 0:
                    continue
                if save == 1 and address not in valid:
                    save_json(self.addresses_path, {"addresses": [*valid, address]})
            candidate = {**draft, "server": address}
            save_json(self.draft_path, candidate)
            draft.update(candidate)
            return

    def edit(self, menu):
        choose = menu.choose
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
            options = [back, labels[0] + (": " + draft["server"] if draft.get("server") else ""),
                       labels[1],
                       labels[2]]
            position = choose(self.tr("Редактировать конфигурацию", "Edit configuration"), options, position)
            if position == 0:
                return
            try:
                if position == 1:
                    self.edit_address(menu, draft)
                    continue
                value = menu.field(labels[position - 1])
                if not value:
                    continue
                field = fields[position - 1]
                candidate = {**draft, field: VALIDATORS[field](value)}
                save_json(self.draft_path, candidate)
                draft.update(candidate)
            except (EOFError, KeyboardInterrupt):
                continue
            except (ProfileError, OSError) as error:
                choose(self.error(error), [back])

    def update(self, menu):
        choose = menu.choose
        tr = self.tr
        back = tr("Назад", "Back")
        base = Path.home() / ".local/share/a1d-tuient"
        failure = tr("Не удалось проверить GitHub/main. Проверьте Git и сеть.",
                     "Could not check GitHub/main. Check Git and network access.")
        try:
            menu.progress(tr("Проверка обновлений…", "Checking for updates…"))
            with available() as release:
                installed = release.installed or "?"
                local = tr("Установлено", "Installed") + f" {__version__} ({installed[:8]})"
                details = f"{local}\nGitHub/main {release.version} ({release.revision[:8]})"
                if release.status == "ahead":
                    choose(tr("Локальная версия новее.", "Local version is newer.") + "\n" + details, [back])
                    return
                if release.status == "current":
                    choose(tr("Обновлений нет.", "No updates.") + "\n" + details, [back])
                    return
                if not active_launcher(base):
                    choose(tr("Запустите a1d из установки sh install.sh.",
                              "Run the a1d installed by sh install.sh.") + "\n" + details, [back])
                    return
                if release.status == "unknown":
                    details += tr("\nКоммит неизвестен. Переустановить?",
                                  "\nUnknown local commit. Reinstall?")
                if choose(details, [back, tr("Обновить", "Update")]) != 1:
                    return
                failure = tr("Не удалось установить обновление. Проверьте venv, pip и свободное место.",
                             "Installation failed. Check venv, pip and available storage.")
                menu.progress(tr("Установка обновления…", "Installing update…"))
                install_release(base, release)
            choose(tr("Обновлено. Перезапустите a1d.", "Updated. Restart a1d."), [back])
        except BlockingIOError:
            choose(tr("Установка уже идёт.", "Another installation is running."), [back])
        except (OSError, SubprocessError, ValueError):
            choose(failure, [back])


def diagnose(path):
    settings = Settings(path)
    try:
        print(settings.check())
        return 0
    except (ProfileError, CoreError, OSError) as error:
        print(settings.error(error), file=sys.stderr)
        return 1


def panel(path, menu, open_chat):
    choose = menu.choose
    settings = Settings(path)
    try:
        language = choose("Язык / Language", ["Русский", "English"],
                          int(settings.language == "en"), escape=None)
        if language is None:
            return 0
        settings.language = ("ru", "en")[language]
        menu.english = language == 1
        save_json(settings.preferences, {"language": settings.language})
        tr = settings.tr
        position = 0
        back = tr("Назад", "Back")
        while True:
            position = choose("A1d05", [tr("Редактировать конфигурацию", "Edit configuration"),
                                       tr("Проверить соединение", "Check connection"),
                                       tr("Обновить клиент", "Update client"), "",
                                       tr("Чат с A1d05", "Chat with A1d05"), tr("Выйти", "Exit")], position, escape=5)
            if position == 0:
                settings.edit(menu)
            elif position == 1:
                try:
                    result = settings.check(menu.progress)
                except (ProfileError, CoreError, OSError) as error:
                    result = settings.error(error)
                choose(result, [back])
            elif position == 2:
                settings.update(menu)
            elif position == 4:
                open_chat()
            else:
                return 0
    except (EOFError, KeyboardInterrupt):
        return 0
    except OSError as error:
        choose(settings.error(error), [settings.tr("Назад", "Back")])
        return 1
