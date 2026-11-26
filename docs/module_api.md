# API модуля — что доступно из скрипта сессии

Справочник в формате «сигнатура + что делает». Всё, что модуль получает, приходит через
объект `app`; прямого доступа к BLE нет.

## Класс Module (базовый)

```python
class Module:
    def init(app)                      # один раз при загрузке сессии
    def tick(app, dt_ms)               # ~20 раз в секунду; должен быть быстрым
    def on_button(app, key, pressed)   # нажатие/отпускание кнопки (только переходы)
    def on_frame(app, key, frame)      # каждый D0-кадр (~100 мс): цвет, углы, батарея
    def on_event(app, key, event)      # события 0x5A/0x5B/0x5C (trigger/untrack/param)
    def on_wheel(app, a, b)            # физическое колесо Coyote (B1 с seq = 0)
    def on_intensity(app, a, b)        # любое изменение фактической интенсивности
    def shutdown(app)                  # остановка сессии: погасить свет, снять волны
```

`key` — строка вида `"pawprint-1"`. `pressed` — `True` при нажатии, `False` при отпускании.

## app (ModuleApp)

```python
def pawprint(key) -> PawPrintDevice | None   # устройство по ключу
def pawprints() -> list[str]                 # ключи всех подключённых PawPrint
@property coyote -> CoyoteDevice | None      # стимулятор, если подключён
def log(message)                             # строка в лог движка (с префиксом [module])

def play_ambient(source=None, channel="A", loop=True)
# постоянная волна канала: путь к .json или Waveform; source=None — снять волну с канала
def play_temp(source=None, channel="A", intensity_delta=0)
# временная волна: играет ОДИН раз, потом возвращается ambient; source=None — снять
# intensity_delta — на сколько изменить интенсивность канала на время волны
#                  (после окончания вернётся к базовому значению)
def is_ambient_playing(channel="A") -> bool  # играет ли постоянная волна канала
def is_temp_playing(channel="A") -> bool     # играет ли сейчас временная волна
def stop_pulses()                            # снять обе волны на обоих каналах

def append_waveform(freqs, ints, channel="A")     # живой кадр (100 мс) в очередь
def append_waveforms(frames, channel="A")         # пачка кадров [(freqs, ints), ...]
def pending_frames(channel="A") -> int            # сколько кадров ещё не проиграно
def clear_waveform(channel="A")                   # очистить очередь кадров

def reset_trigger(pawprint_key)                   # 0x5F: обнулить параметр триггера PawPrint

def window(title="Модуль", size=(360, 360))  # отдельное окно модуля (Toplevel), см. ниже

def after(delay_ms, callback) -> int         # однократный таймер
def every(interval_ms, callback) -> int      # повторяющийся таймер
def cancel(timer_id)                         # снять таймер
```

Каналы независимы: на A и B можно держать разные волны одновременно.

Таймеры живут на цикле движка, а колбэк вызывается в Tk-потоке (как `tick`). При
остановке сессии все таймеры модуля снимаются автоматически — висящих вызовов не остаётся.

## Живые кадры (динамические волны)

Модуль может считать сигнал сам — например, синусами — и складывать кадры в очередь,
откуда их забирает цикл `B0`:

```python
import math

def tick(self, app, dt_ms):
    self.time += dt_ms / 1000.0
    if app.pending_frames("A") > 3:      # не копим задержку
        return
    freq = [int(20 + 5 * math.sin(self.time * 11 + i)) for i in range(4)]
    level = [int(60 + 20 * math.sin(self.time * 1.9))] * 4
    app.append_waveform(freq, level, "A")     # один кадр = окно 100 мс
```

| Метод | Что делает |
|---|---|
| `append_waveform(freqs, ints, channel="A")` | добавить один кадр: 4 частоты (1…255) и 4 интенсивности (0…100); `False`, если Coyote не подключён |
| `append_waveforms(frames, channel="A")` | добавить пачку `[(freqs, ints), ...]`; тоже возвращает `bool` |
| `pending_frames(channel="A") -> int` | сколько кадров ещё не проиграно — для темпа |
| `clear_waveform(channel="A")` | очистить очередь |

Приоритет источников на канал: **temp → живая очередь → ambient → тишина**.
Очередь держит до 100 кадров (10 секунд); при переполнении выбрасывается самый старый,
чтобы задержка не росла. Цикл `B0` общий, поэтому добавление кадров не сбивает ритм.

> ⚠️ **Не крутите `while` без ограничения в `tick`.** Если Coyote не подключён,
> `append_waveform` возвращает `False`, а `pending_frames` — `0`: условие
> `while pending < 3` никогда не выполнится, и приложение зависнет (тик идёт в Tk-потоке).
> Правильно — проверить устройство и ограничить число итераций:
>
> ```python
> def tick(self, app, dt_ms):
>     if app.coyote is None:
>         return
>     for _ in range(3):
>         if app.pending_frames("A") >= 3:
>             break
>         if not app.append_waveform(freqs, ints, "A"):
>             break
> ```

Пример — `user_logic/sine_demo.py`.

## Триггер PawPrint

Если устройство настроено мобильным приложением, у него может быть выбран режим
триггера. При подключении мы всё равно отправляем `0x50` в режиме no-trigger, так что
конфигурация приложения заменяется нашей. Отдельно можно обнулить накопленный параметр:

```python
app.reset_trigger("pawprint-1")   # команда 0x5F
```

Команда сбрасывает параметр триггера в 0, но не снимает активные состояния — если
триггер уже сработал, его нужно выключить самим режимом (`0x50` no-trigger).

## Окно модуля

`app.window(...)` создаёт отдельный `Toplevel` и возвращает его. Создавать в `init`
(это Tk-поток). Все окна закрываются автоматически при остановке сессии.

```python
win = app.window("Калибровка", (420, 420))
win.layout("grid")        # "grid" (по умолчанию, квадратная сетка) | "column" | "row" | "free"
```

### Виджеты

| Метод | Что даёт |
|---|---|
| `win.touchpad(caption, on_enter, on_leave, on_touch, on_release)` | площадка с координатами 0…1 |
| `win.button(text, on_click, on_press, on_release)` | кнопка |
| `win.field(caption, value, minimum, maximum, step, on_change)` | LCD-счётчик с подписью |
| `win.slider(caption, value, minimum, maximum, step, on_change)` | плавная регулировка |
| `win.bar(caption, value, maximum)` | полоса-индикатор, `set()/get()` |
| `win.pill(caption, options, value, on_change)` | переключатель из вариантов |
| `win.paw_selector(caption, on_change)` | выбор одного PawPrint по цвету |
| `win.label(text)` | текстовая строка |
| `win.group(caption, layout="column")` | контейнер с теми же фабриками внутри |
| `win.layout(mode)` | перестроить раскладку |
| `win.free(widget, x, y, w, h)` | ручное размещение в долях 0…1 (включает режим `free`) |
| `win.on_close(callback)` / `win.close()` | закрытие окна |

Тачпад:

```python
pad = win.touchpad("Зона", on_touch=lambda x, y: print(x, y))
pad.relative(120, 40)        # -> (0.6, 0.45) для площадки 200×90
pad.get_rel_mouse_pos()      # последняя позиция в долях 0…1
```

Кнопка: `on_click` — по отпусканию внутри, `on_press` / `on_release` — по факту нажатия.

Поле: `field.get()`, `field.set(value, notify=False)`; `on_change(value)` при изменении.

Слайдер: `slider.get()`, `slider.set(value, notify=False)`, значение округляется по `step`.

Бар: `bar.set(value)`, `bar.get()`.

Пилюля: `pill.get()`, `pill.set(value, notify=False)`.

Выбор PawPrint: `selector.get() -> key|None`, `selector.set(key, notify=False)`; фишки сами
обновляются, когда устройства подключаются/отключаются. Цвет фишки = цвет основного
индикатора устройства.

Группа: `win.group("Заголовок")` — контейнер, внутри те же методы (`group.field(...)`,
`group.button(...)`); в раскладке окна группа занимает одну ячейку.

Пример целиком — `user_logic/ui_demo.py`.


## PawPrintDevice

```python
def set_led(color: LedColor)                  # 0x70 <color>: постоянный цвет плечевых огней
def set_led_blink(c1, c2, speed)              # 0x70 <c1> <c2> <speed>; speed: 1 медленно, 2 быстро, 3 стоп

@property connected -> bool                   # живо ли соединение
@property battery -> int | None               # заряд из 0x51
@property raw_frame -> RawFrame | None        # последний D0-кадр
@property indicator_color -> int | None       # текущий цвет основного индикатора

def on_raw(callback)                          # подписка: callback(RawFrame)
def on_event(callback)                        # подписка: callback(DeviceEvent)
```

## CoyoteDevice

```python
def set_strength(channel, value)              # абсолютная интенсивность 0..200 (зажимается soft limit)
def add_strength(channel, step)               # += step
def reduce_strength(channel, step)            # -= step

@property intensity_a, intensity_b -> int     # фактические значения из B1
@property streaming -> bool                   # идёт ли сейчас волна
@property battery -> int | None

def set_soft_limit(channel, value)            # 0..200, уходит командой BF
def set_frequency_balance(channel, value)     # 0..255, параметр 1 (BF)
def set_intensity_balance(channel, value)     # 0..255, параметр 2 (BF)

def play_ambient(waveform, channel="A", loop=True)   # на устройстве напрямую; None — снять
def play_temp(waveform, channel="A", intensity_delta=0)  # одноразовая; None — снять
def is_ambient_playing(channel="A") -> bool
def is_temp_playing(channel="A") -> bool
def stop_pulses()                                    # тишина на обоих каналах
def disable_output()                                 # стоп: интенсивность 0/0 + тишина
```

## LedColor (IntEnum)

```python
LedColor.OFF, YELLOW, RED, PURPLE, BLUE, CYAN, GREEN, WHITE
```

Значения — обычные int (0…7), можно передавать куда угодно как число.

## Волны

```python
Waveform.load(path) -> Waveform              # из JSON: {"name", "loop", "frames": [{"freq": [4], "int": [4]}]}
Waveform.constant(freqs, ints, name="manual")# один кадр, в цикле
Waveform(name, frames, loop=True)            # из готовых WaveFrame

WaveFrame(freqs=(…4…), ints=(…4…))           # 4 пары на окно 100 мс
```

Кадр = одно выходное окно 100 мс: 4 значения частоты (10…240, это период в мс) и
4 значения интенсивности (0…100).

## Входящие данные

```python
RawFrame:
    color: int            # 0..7, цвет основного индикатора
    sequence: int         # номер кадра, 0..255
    button_pressed: bool
    acceleration: int     # 0..255
    angle_x, angle_y, angle_z: int   # -128..127 (знаковые)
    external_voltage: int # 0..210 -> 0.00..2.10 В

DeviceEvent:
    kind: str             # "activate" | "deactivate" | "param_change"
    event_id: int
    param: int
```

## Чего пока нет

```python
app.add_intensity(channel, delta)   # инкремент через промежуточный аккумулятор
```

Временное изменение интенсивности уже есть — через `intensity_delta` у `play_temp`.
