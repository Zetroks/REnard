# Waves and sensation

These are working notes for a future wave generator. Sources are the official
DG-LAB documentation, the Restim project wiki and TENS/electrotactile stimulation
material (links at the end). Everything about sensation is an averaged observation;
sensitivity differs from person to person.

## Overview

Three parameters are independent: channel intensity (how loud the sensation is),
pulse frequency (the rhythm) and pulse intensity (the width and sharpness of a single
pulse). The protocol expresses frequency as a compressed period, the output is locked to
100 ms windows of four 25 ms slots, and one invalid value silences a whole channel.

## Quick reference

| Quantity | Range | Read it as |
|---|---|---|
| Channel intensity | 0…200 | volume; zero means silence |
| Pulse frequency | 10…240 | compressed period code; 10 = 100 Hz, 240 = 1 Hz |
| Pulse intensity | 0…100 | width / sharpness |
| Output window | 100 ms = 4 × 25 ms | one `B0` frame |
| Invalid value in a channel set | — | all four pairs of that channel are dropped |

## 1. Three independent parameters

| Parameter | Where it lives | Range | What it is responsible for |
|---|---|---|---|
| **Channel intensity** | `B0`, bytes 3–4 | 0…200 | amplitude (voltage). Zero — the channel is silent |
| **Pulse frequency** | `B0`, 4 bytes per channel | 10…240 (compressed period) | rhythm: from "click… click" to "bzzz" |
| **Pulse intensity** | `B0`, 4 bytes per channel | 0…100 | width of a single pulse: "soft/tingly" ↔ "sharp/burning" |

Important: frequency and "pulse strength" are shape, while the volume of the sensation is
set by the **channel intensity**. The same wave feels completely different at level 10 and
at level 60.

## 2. Frequency → sensation

In the protocol the frequency is written as a **period in milliseconds** (compressed into
10…240), so "10" is 100 Hz (the fastest) and "240" is 1 Hz (the slowest).

| Value in the wave | Pulse period | Pulse rate | How it feels |
|---|---|---|---|
| 10 | 10 ms | 100 Hz | fine vibration, a "buzz" |
| 20 | 20 ms | 50 Hz | even, smooth vibration |
| 50 | 50 ms | 20 Hz | a "tremor", pushes still distinguishable |
| 100 | 100 ms | 10 Hz | frequent tapping, "pa-pa-pa" |
| 200 | 600 ms | ~1.7 Hz | slow rhythm, every push separate |
| 240 | 1000 ms | 1 Hz | rare, very "discrete" clicks |

Above 100 the transmitted value is a compressed code, not milliseconds: `100…200` covers
100…600 ms and `200…240` covers 600…1000 ms (the formula is in
[Coyote 3.0 protocol](coyote_v3.md)). To target 200 ms (5 Hz), send 120.

From observations (Restim, DG-LAB documentation):

- **up to ~30–35 Hz** each "packet" is perceived as a separate event — vibration or tapping;
- **35–55 Hz** — "flutter": an intermediate state, felt as slightly ragged;
- **around 55–65 Hz** the packets merge and the sensation becomes smooth;
- **100–200 Hz** — nerve endings reach their frequency ceiling: the sensation becomes finer
  but can turn sharper and more unpleasant at the same level;
- **10 Hz** is often described as "coarse", **50 Hz** as "smooth", **100 Hz** as slightly
  smoother but sharper;
- many people like the "slightly rough" **30–40 Hz** range.

## 3. Pulse intensity (0…100) → character

This is the pulse width: the wider it is, the more energy in a single discharge.

| Value | Sensation |
|---|---|
| 0–20 | barely noticeable tingling, "pins and needles" |
| 20–40 | clear tingling, soft |
| 40–70 | noticeable burning/stinging, "itchy" |
| 70–100 | sharp, "needles"; at high frequencies — burning |

In V2 this was parameter `Z` (0…31), and the rule was: `Z > 20` — strong burning, small `Z`
— tingling. In V3: `pulse intensity ≈ Z × 5`, so 100 ≈ the former Z=20.

Practical conclusion: **sharpness** is controlled by the pulse intensity, **volume** by the
channel level. If you want "stronger but not meaner", raise the channel and lower the pulse.

## 4. Timing that constrains everything

- The device plays a **100 ms** window split into **4 slots of 25 ms**. One `B0` = one window.
- A frequency can set a period **longer** than the window (for example 200 ms = 5 Hz). The
  device then stretches it across several windows; to avoid phase jumps, **repeat the same
  value** while the "slow" section lasts.
- People barely notice fast frequency changes: changing it more often than once per 100 ms
  is usually pointless and sometimes mushy. For an instant rhythm it is more reliable to
  change the **pulse intensity** than the frequency.
- If a channel set contains an invalid value (for example intensity 101), all four pairs of
  that channel are dropped and the channel is silent.

## 5. Scenarios

**Breathing.** A slow envelope on pulse intensity at a constant frequency of 10 (100 Hz):
0 → 20 → 40 → 60 → 80 → 100 → hold → 0. Gives a "rolling wave". Our
`waves/breathing.json`: 12 frames = 1.2 s.

**Tide.** Both frequency and intensity change slowly: from 10 (100 Hz) to 42 (~24 Hz) and
back, with the intensity dipping to zero between "waves". Gives a "surge and recede" with a
different texture on the way up and down. Our `waves/tide.json`: 22 frames = 2.2 s.

**Metronome / steps.** Frequency 200–240 (period 600…1000 ms, ~1.7…1 Hz), pulse 50–70,
short bursts — rare, distinct pushes.

**"Rain".** Random short bursts: frequency 10–30, pulse 60–90 in one frame out of several,
zeros in the rest. Feels like a series of pinpricks.

**Warm background.** Frequency 20–30 (50–33 Hz), pulse 20–35, steady. A soft "hum" on which
rare accents on top are clearly noticeable.

**Sharp accent.** One frame: frequency 10, pulse 100. Used as a "hit" in a rhythm or as a
temporary wave over a background.

## 6. Parameter presets for the generator

| Preset | Frequency | Pulse | Envelope |
|---|---|---|---|
| calm | 20–30 | 20–40 | steady |
| breath | 10 | 0→100→0 | sine, 2–4 s per cycle |
| tide | 10→42→10 | 0→100→0 | sine with a dip to 0 |
| steps | 200–240 | 50–70 | short bursts every 0.5–1 s |
| rain | 10–30 | 60–90 | random bursts |
| accent | 10 | 100 | one frame |

## 7. Generator rules

1. Everything is counted in **100 ms** frames, with 4 pairs of 25 ms inside a frame.
2. Keep the frequency in the "human" zones: 10 (100 Hz) … 240 (1 Hz); the protocol will
   not pass values above 240 anyway.
3. Smooth changes — at most one step per frame; sharp changes — as single frames.
4. Keep the pulse intensity below 100 only when softness is needed; 100 already "burns" at
   high frequencies.
5. Repeat slow frequencies (period > 100 ms) for at least 2–3 frames in a row.
6. Every wave must have a zero entry and exit point (start and end with zero pulse
   intensity), otherwise there is a click at the seam.

## 8. Frequency ceiling: is 200 Hz possible?

Short answer: **not in the specification; in practice you have to test on your own
device.**

What the documents say:

- V3 protocol: the frequency value in `B0` is a **compressed period** of `10…240`, that is
  10 ms…1000 ms = **100…1 Hz**. Values outside the range (including below 10) cause "all
  four pairs of the channel to be dropped", according to the specification.
- The official app's manual editor: the frequency slider is `10…1000 ms` — the same
  1…100 Hz.
- The **V2** protocol was more generous: `X` (1…31) — that many milliseconds of one pulse,
  `Y` — the pause. The period `X + Y` could be 1 ms (with `X=1, Y=0`), that is theoretically
  up to **1000 Hz**; in practice apps ran bursts at 100 Hz and above.

Where "200 Hz through a third-party app" comes from: it is `5` in the frequency byte
(5 ms = 200 Hz). The documentation does not describe such a byte, but the device receives
the raw value, and the only question is what the firmware does with it — accepts it, clamps
it to 10, or drops the channel.

How to test on your own Coyote:

1. In the app, open **Pulse test**, enter `5` (or any value 1…255) in the frequency fields —
   values outside the documented range are highlighted in red, but they go to the device as
   they are. Press `Send` and raise the level.
2. Or with a script:

```bash
python tools/freq_probe.py 10 5 10   # control: 10 = 100 Hz, should be felt
python tools/freq_probe.py 5 5 10    # 5 = 200 Hz, outside the specification
```

The script connects, sets the channel A level, runs a constant wave and prints the frame
count; by feel you can tell whether the channel plays or is silent. Start at level 5.

> [!WARNING]
> This is real output on electrodes. Start at a low level, raise it gradually and keep the
> soft limit low.

If the frequency works, it can be used in waves: in JSON add `"extended": true` (otherwise
values are clamped to 10), or in code
`Waveform.constant([5, 5, 5, 5], [60, 60, 60, 60], extended=True)`.

Caveats:

- even if the firmware accepts 5 ms, the physics of the pulse (width, energy) may limit the
  real output — "200 Hz" will not necessarily feel like clean 200 Hz;
- nerve endings hit a limit at about 100–200 Hz: above that the sensation stops being
  "faster" and becomes "sharper"
  ([Restim](https://github.com/diglet48/restim/wiki/pulse-rate));
- at high frequencies burns are more dangerous: the same energy is delivered more often, so
  raise the level gradually and keep the soft limit low.

## 9. Sources

- [DG-LAB: Understanding Coyote Pulses](https://github.com/dungeonlab-open/dglab-bluetooth-protocol/blob/main/coyote/README.md) — period, frequency compression, windows.
- [LemoBits/DGLAB-docs: waveform.md](https://github.com/LemoBits/DGLAB-docs/blob/main/docs/waveform.md) — the "frequency → sensation" table, 10…240 compression.
- [LemoBits/DGLAB-docs: coyote-v2.md](https://github.com/LemoBits/DGLAB-docs/blob/main/docs/coyote-v2.md) — pulse width (Z) and sharpness.
- [diglet48/restim: pulse rate](https://github.com/diglet48/restim/wiki/pulse-rate) — 35/55/65 Hz thresholds, "flutter", observations on 10/50/100 Hz.
- [TENS: how frequency and pulse duration influence stimulation](https://www.ostomedica.com/es/how-tens-frequency-and-pulse-width-influence-stimulation.html) — the general logic "frequency = rhythm, width = strength".
- [Coyote Game Hub: pulse data](https://deepwiki.com/hyperzlib/DG-Lab-Coyote-Game-Hub/6-pulse-data-and-waveforms) — how apps pack four 25 ms slots.

## See also

- [Coyote 3.0 protocol](coyote_v3.md) — where frequency and intensity sit in `B0`.
- [numpy frames](frames.md) — generating these values from signals.
- [Module API](module_api.md) — playing waves and pushing live frames.
- [Scripting layer](scripting.md) — the ambient/temp layer model.
