# REnard

**Контроллер DG-LAB Coyote 3.0 и PawPrint 1.1** — Windows-приложение на Python + tkinter:
BLE-управление, волны в JSON, модули на Python с собственными окнами, симулятор без
железа и песочница для пользовательского кода.

![Главное окно REnard](docs/images/main_log_preview.png)

## Возможности

- **Coyote 3.0**: автопоиск и подключение по BLE, каналы A/B, LCD-интенсивность
  (`−` / `+` / колесо), soft limits и балансы (`BF`), поток импульсов `B0` 100 мс,
  подтверждения `B1` (включая физическое колесо), мгновенный STOP.
- **PawPrint 1.1**: кадры `D0` (кнопка, ускорение, углы, напряжение), плечевые огни,
  свой цвет индикатора у каждого устройства, сброс триггера `0x5F`.
- **Волны**: JSON-описание кадров, ambient в цикле, temp один раз с возвратом ambient,
  свой источник на каждый канал.
- **Модули**: класс `Module` с `init/tick/on_*/shutdown`, окно модуля (тачпад, кнопки,
  LCD, слайдеры, бары, пилюли, группы, выбор PawPrint, холст), таймеры `app.after/every`,
  живые кадры `app.append_waveform`.
- **numpy-DSL**: `frame = Frame(t, freq=50, amp=60); frame += frame.sin(1.5) * 25 + frame.noise(3)`.
- **Симулятор**: виртуальные Coyote и PawPrint, окно с движками интенсивности,
  осциллограммами, кнопкой, ускорением, гизмо углов и цветом — работа без железа.
- **Редактор модулей**: подсветка Pygments, автодополнение Jedi, подсказки сигнатур,
  номера строк, IDE-навигация, блокировка сохранения при запущенной сессии.
- **Лог** под панелями PawPrint: перехват stdout/stderr, работает в exe без консоли.
- **Песочница**: белый список импортов, урезанные builtins, проверка AST, аудит-хук —
  подробности и каталог атак в [`docs/sandbox.md`](docs/sandbox.md).

## Скриншоты

| Панели устройств | Окно модуля |
|---|---|
| ![Панели](docs/images/panel_preview.png) | ![Модуль](docs/images/module_ui_preview.png) |

| Симулятор | Numpy lab |
|---|---|
| ![Симулятор](docs/images/simulator_preview.png) | ![Numpy lab](docs/images/numpy_lab_preview.png) |

| Редактор модулей |
|---|
| ![Редактор](docs/images/editor_preview.png) |

## Быстрый старт

### Готовая сборка

| Что | Где |
|---|---|
| exe (без консоли) | `dist/estim/estim.exe` + папка `_internal` рядом |
| портативная папка | `dist/estim-portable/run.bat` |

Обе сборки не требуют установленного Python. Папки `waves/` и `user_logic/` рядом
с exe — обычные, их можно править.

> exe нельзя переносить отдельно от `_internal`: получите «Failed to load Python DLL».

### Из исходников

```bash
run.bat            # создаст .venv, поставит зависимости и запустит main.py
```

или вручную:

```bash
pip install -r requirements.txt
python main.py
```

Без установки SDK: `main.py` добавляет `_vendor/` в конец `sys.path` (установленный
пакет имеет приоритет), поэтому часть зависимостей может лежать локально.

## Структура

```
main.py              точка входа
run.bat              запуск через .venv (создание окружения, установка зависимостей)
engine/              движок: устройства, BLE-протоколы, волны, модули, песочница
  device.py          CoyoteDevice / PawPrintDevice, разбор кадров
  engine.py          Engine: скан, подключение, состояние, модульная сессия
  module.py          Module / ModuleApp / ModuleHost
  waveform.py        волны, очередь кадров, плеер
  frame.py           numpy-DSL кадров
  simulator.py       виртуальные устройства
  sandbox.py         песочница модулей
  logbus.py          шина вывода для панели лога
ui/                  интерфейс: панели, редактор, окно модуля, окно симулятора
waves/               волны в JSON (breathing, tide, beep)
user_logic/          примеры модулей (wave_lab, numpy_lab, ui_demo, button_blink, ...)
docs/                протокол, API модулей, волны, кадры numpy, безопасность
tools/               оффлайн-проверки и рендер превью
_vendor/             локальные копии зависимостей (в git не входит)
```

## Модули

Один модуль на сессию: **Load module…** выбирает файл, **Start** запускает,
**Stop** выгружает. Минимальный модуль:

```python
from engine import Module

class MyModule(Module):
    def init(self, app):
        self.window = app.window("Мой модуль", (320, 240))
        self.power = self.window.field("Сила", 0, 0, 100)

    def tick(self, app, dt_ms):
        pass

    def on_button(self, app, key, pressed):
        if pressed and app.coyote is not None:
            app.coyote.set_strength("A", self.power.get())
```

Полный справочник — [`docs/module_api.md`](docs/module_api.md), примеры —
`user_logic/`, шаблон — `user_logic/example.py`.

## Волны

```json
{
  "name": "Tide",
  "loop": true,
  "frames": [
    {"freq": [40, 40, 40, 40], "int": [10, 20, 30, 40]},
    {"freq": [60, 60, 60, 60], "int": [40, 30, 20, 10]}
  ]
}
```

Частота — это период в миллисекундах (`10` = 100 Гц, `240` ≈ 1 Гц), интенсивность
`0…100`. Ощущения от разных частот и правила составления — [`docs/waves.md`](docs/waves.md).

## Документация

| Файл | О чём |
|---|---|
| [`docs/coyote_v3.md`](docs/coyote_v3.md) | протокол Coyote 3.0: `B0`, `BF`, `B1`, частота, статус реализации |
| [`docs/module_api.md`](docs/module_api.md) | API модуля: `app`, устройства, волны, окно, таймеры, кадры |
| [`docs/frames.md`](docs/frames.md) | numpy-DSL `engine.Frame`: сигналы, сборка, темп |
| [`docs/waves.md`](docs/waves.md) | частота/интенсивность → ощущения, пресеты, правила |
| [`docs/sandbox.md`](docs/sandbox.md) | модель безопасности модулей, каталог атак, границы |
| [`docs/scripting.md`](docs/scripting.md) | замысел скриптового слоя и план развития |

## Тесты

Все проверки оффлайн, без железа:

```bash
python tools/smoke_pawprints.py   # протокол PawPrint: команды, кадры, события
python tools/smoke_engine.py      # Engine: скан, оба устройства, B0/BF/B1, STOP
python tools/smoke_panel.py       # панели устройств
python tools/smoke_coyote_ui.py   # LCD-счётчики и панель Coyote
python tools/smoke_module.py      # модульный слой, таймеры, сессия
python tools/smoke_module_ui.py   # виджеты окна модуля, раскладки, колесо
python tools/smoke_waveform.py    # волны: ambient, temp, живые кадры
python tools/smoke_frame.py       # numpy-DSL кадров
python tools/smoke_sandbox.py     # каталог атак на песочницу
python tools/smoke_simulator.py   # виртуальные устройства
python tools/smoke_log.py         # панель лога и перехват вывода
python tools/smoke_editor.py      # редактор: подсветка, jedi, блокировки
python tools/smoke_state.py       # сохранение состояния
```

Превью интерфейса пересобираются скриптами `tools/preview_*.py` (нужен Pillow).

## Сборка

```bash
python tools/build_portable.py    # dist/estim-portable/ — исходники + venv + _vendor
tools\build_exe.bat               # dist/estim/estim.exe — PyInstaller onedir, без консоли
```

`build_exe.bat` ставит PyInstaller, собирает onedir-сборку, кладёт рядом `waves/`,
`user_logic/`, `docs/`, пишет `ЧИТАЙ.txt` и удаляет промежуточную папку `build/`.

## Безопасность

Модули — недоверенный код, поэтому загрузка идёт через песочницу: белый список
импортов, урезанные builtins, проверка AST (dunder-атрибуты, `.format`, файловые
функции numpy) и аудит-хук на время выполнения. Это останавливает запуск процессов,
сеть, файлы, реестр, DLL и обходы через интроспекцию. Границы и остаточные риски
честно описаны в [`docs/sandbox.md`](docs/sandbox.md): полную гарантию даст только
отдельный процесс, план там же.

## Железо и протоколы

- **Coyote 3.0** — BLE V3: сервис `0x180C`, запись `0x150A`, уведомления `0x150B`,
  батарея `0x1500`. Команды `B0` (20 байт каждые 100 мс), `BF` (soft limits и балансы,
  без ответа — повторяем после каждого подключения), `B1` (фактические интенсивности).
- **PawPrint 1.1** — SDK `dg_lab_devices`, поверх него протокольно-точный raw-режим:
  после подключения `50 <color> 00` + нули (no-trigger), затем `50 <color> D0 01`
  + нули. В SDK 0.1.0 отсутствует обязательный байт `01`, поэтому используется
  подкласс `_ProtocolPawPrints`.

## Лицензия

Лицензия пока не выбрана — если планируете публиковать репозиторий, добавьте
`LICENSE` (например, MIT) и укажите её здесь.
