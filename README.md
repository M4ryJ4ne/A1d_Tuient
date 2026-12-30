# A1d_Tuient

Терминальный клиент для A1dOS Core. `a1d` открывает чат, `a1d config` настраивает адрес Core, токен устройства и SHA‑256 отпечаток CA. `a1d config --check` проверяет подключение.

## Установка

Нужны Git, Python 3.10+ и pip с поддержкой venv.

**Linux, Termux, macOS**

```sh
git clone https://github.com/M4ryJ4ne/A1d_Tuient.git A1d_Tuient && cd A1d_Tuient && sh install.sh
```

Установщик настраивает PATH для Bash, sh и Zsh, включая Oh My Zsh. Откройте новую сессию после установки. Если Zsh запущен поверх другой оболочки, используйте `sh install.sh zsh`.

**Windows CMD**

```bat
git clone https://github.com/M4ryJ4ne/A1d_Tuient.git A1d_Tuient && cd A1d_Tuient && py -3 -m venv .venv && .venv\Scripts\python.exe -m pip install --no-deps . && .venv\Scripts\activate.bat
```

При первом запуске `a1d` откроет настройки. Выберите язык, введите адрес сервера, токен устройства и отпечаток CA из панели Core. Нажмите «Проверить соединение», затем «Чат с A1d05». `a1d --plain` включает принудительный текстовый режим без темы. Для панели на Windows требуется поддержка curses.

В панели используйте стрелки ↑/↓ и Enter. Обновление проверяет основную ветку [зеркала GitHub](https://github.com/M4ryJ4ne/A1d_Tuient) по версии и коммиту. Список проектов открывается по Tab или кнопке Projects, если Core поддерживает проекты. В Termux для возврата клавиатуры коснитесь строки `a1d ›`, при необходимости повторите тап.
