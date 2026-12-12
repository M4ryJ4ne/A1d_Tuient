import ipaddress
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class Profile:
    server: str
    token: str = field(repr=False)
    ca_sha256: str
    ca_pem: str | None = None

    def __post_init__(self):
        for name, validator in VALIDATORS.items():
            object.__setattr__(self, name, validator(getattr(self, name)))
        if self.ca_pem is not None and not isinstance(self.ca_pem, str):
            raise ProfileError("Неверный формат сохранённого сертификата CA.")


def validate_server(value):
    try:
        address = urlsplit(value)
        host, port = address.hostname, address.port
        if (address.scheme != "https" or not host or port is None or port == 0
                or address.username is not None or address.path not in ("", "/")
                or re.search(r"[\s\x00-\x1f\x7f?#\\%]", value)):
            raise ValueError
        try:
            ipaddress.ip_address(host)
        except ValueError:
            labels = host.rstrip(".").split(".")
            if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                       for label in labels):
                raise ValueError
        authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        if address.netloc.lower() != authority:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ProfileError("Укажите HTTPS-адрес с портом, например https://core.example:8443.") from None
    return f"https://{authority}"


def validate_token(value):
    if not isinstance(value, str) or not re.fullmatch(r"[!-~]+", value):
        raise ProfileError("Нужен непустой токен устройства без пробелов.")
    return value


def validate_fingerprint(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ProfileError("Отпечаток CA должен содержать 64 шестнадцатеричных символа.")
    return value.lower()


VALIDATORS = {"server": validate_server, "token": validate_token, "ca_sha256": validate_fingerprint}


def profile_path():
    root = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    current = root / "a1d-tuient" / "profile.json"
    previous = root / "a1d05-cli" / "profile.json"
    if not current.exists() and previous.is_file():
        return previous
    return current


def load_profile(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Profile(**data)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError):
        raise ProfileError("Профиль клиента не удалось прочитать. Проверьте его через a1d config.") from None


def save_profile(path, profile):
    save_json(path, asdict(profile))


def save_json(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            with handle:
                json.dump(data, handle, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
