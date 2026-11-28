# REnard documentation

Reference material for REnard's devices, module API and waveform format. Start with
[Coyote 3.0 protocol](coyote_v3.md) if you are working on the BLE side, or with
[Module API](module_api.md) if you are writing a module.

## Devices and protocols

| Document | What it covers |
|---|---|
| [Coyote 3.0 protocol](coyote_v3.md) | BLE V3: GATT layout, `B0`/`BF`/`B1`, intensity modes, frequency compression, implementation status |

## Writing modules

| Document | What it covers |
|---|---|
| [Module API](module_api.md) | the `Module` class, the `app` object, devices, wave layers, live frames, timers, the module window and its widgets |
| [Module UI](ui.md) | the widget and layout catalogue for module windows, plus what is not implemented yet |
| [Scripting layer](scripting.md) | design notes for the module session: thread model, wave layers, waveform JSON, latency, editor |

## Waveforms

| Document | What it covers |
|---|---|
| [Waves and sensation](waves.md) | frequency/intensity → sensation, timing limits, presets, generator rules, the 200 Hz question |
| [numpy frames](frames.md) | the `engine.Frame` DSL: signals, composition, clamping, pacing a live frame queue |

## Security

| Document | What it covers |
|---|---|
| [Module sandbox](sandbox.md) | import allowlist, stripped builtins, AST checks, audit hook, attack catalogue, limits and residual risks |
