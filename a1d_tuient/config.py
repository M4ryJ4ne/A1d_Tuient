import sys
import warnings
from getpass import GetPassWarning, getpass

from .core import Client, CoreError
from .profile import Profile, ProfileError, load_profile, save_profile


def edit_profile():
    server = input("HTTPS-адрес с портом: ").strip()
    fingerprint = input("SHA-256 отпечаток CA: ").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        token = getpass("Токен устройства: ")
    return Profile(server, token, fingerprint)


def verify_and_save(path, profile):
    client = Client(profile)
    if client.initial_state is None:
        client.state()
    verified = client.profile
    if verified != profile or not path.exists():
        save_profile(path, verified)
    print(f"Доступ к Core подтверждён ({client.mode}).")
    return verified


def diagnose(path):
    try:
        profile = load_profile(path)
        if profile is None:
            print("Профиль отсутствует. Откройте a1d config.", file=sys.stderr)
            return 1
        print(f"Core: {profile.server}", flush=True)
        verify_and_save(path, profile)
    except (ProfileError, CoreError) as error:
        print(error, file=sys.stderr)
        return 1
    except OSError:
        print("Сохранить профиль не удалось.", file=sys.stderr)
        return 1
    return 0


def panel(path):
    try:
        current = load_profile(path)
    except ProfileError as error:
        print(error)
        current = None
    status = "ещё не проверено"
    while True:
        print("\nA1d_Tuient · настройки клиента")
        print(f"Core: {current.server}" if current else "Профиль ещё не настроен.")
        if current:
            print(f"Состояние: {status}")
        print("1. Настроить подключение")
        if current:
            print("2. Проверить подключение")
        print("0. Выход")
        try:
            choice = input("Выбор> ").strip()
            if choice == "0":
                return 0
            if choice == "1":
                current = verify_and_save(path, edit_profile())
                status = "доступ подтверждён"
            elif choice == "2" and current:
                status = "проверка не пройдена"
                current = verify_and_save(path, current)
                status = "доступ подтверждён"
            else:
                print("Укажите пункт меню.")
        except (ProfileError, CoreError) as error:
            print(error)
        except GetPassWarning:
            print("Для скрытого ввода токена нужен интерактивный терминал.")
            return 1
        except OSError:
            print("Сохранить профиль не удалось.")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
