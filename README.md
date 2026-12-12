# A1d_Tuient

Терминальный клиент для A1dOS Core. `a1d` открывает чат, `a1d config` настраивает адрес Core, токен устройства и SHA‑256 отпечаток CA. `a1d config --check` проверяет подключение.

## Установка

Нужны Git, Python 3.10+ и pip с поддержкой venv. Замените `URL_РЕПОЗИТОРИЯ` на адрес репозитория.

**Linux, Termux, macOS**

```sh
git clone "URL_РЕПОЗИТОРИЯ" A1d_Tuient && cd A1d_Tuient && python3 -m venv .venv && .venv/bin/python -m pip install --no-deps . && . .venv/bin/activate
```

**Windows CMD**

```bat
git clone "URL_РЕПОЗИТОРИЯ" A1d_Tuient && cd A1d_Tuient && py -3 -m venv .venv && .venv\Scripts\python.exe -m pip install --no-deps . && .venv\Scripts\activate.bat
```

После установки запустите `a1d config` и вставьте адрес сервера, токен устройства и отпечаток, которые выдаст сам сервер Core, затем `a1d`. `a1d --plain` включает принудительный текстовый режим без темы. На Windows штатный Python использует текстовый режим.
