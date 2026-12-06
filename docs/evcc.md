# Using the Anker SOLIX V1 with evcc

Two ways, pick one. If you run Home Assistant, use **A**.

| | **A. Through Home Assistant** (recommended if you run HA) | **B. Directly over Modbus** |
|---|---|---|
| Who talks Modbus to the charger | only Home Assistant | evcc (and HA read-only, if it also shows the charger) |
| Modbus connections used | 1 of 2 | 1–2 of 2 |
| Entities in HA | full set from this integration | read-only values; no controls, no current limit |
| Current limit protection (see below) | yes, by Home Assistant | no, only evcc's loadpoint maximum |
| If Home Assistant is down | evcc cannot control the charger; after the charger's communication timeout it falls back to its own settings | evcc keeps working |
| Phase switching 1p/3p | yes | yes |

## Why evcc should go through Home Assistant

- **The charger accepts at most two Modbus TCP clients.** If Home Assistant and evcc both
  connect, both slots are taken. Nothing else can connect then, e.g. the day-one check
  script or a second tool. With A, only Home Assistant connects and one slot stays free.
- **One place writes the charging current.** With A, every change goes through this
  integration. It enforces the current limit, keeps the communication timeout alive and
  never writes phase *auto* (21005 = 0). With B, Home Assistant must stay read-only.
  Otherwise two controllers overwrite each other's current and phase settings.
- **Nothing to install in evcc.** evcc already ships a *Home Assistant* charger. You only
  fill in the entity IDs, which are fixed (see the table below).

Use B only without Home Assistant, or if evcc must keep charging while Home Assistant is
down.

## How the current limit works

The integration has two number entities:

| Entity | What it is | Stored where |
|---|---|---|
| **Current limit** `number.anker_v1_current_limit` (settings) | your cap, e.g. 14 A for the wiring | **in Home Assistant** (restored after restart) |
| **Charging current** `number.anker_v1_max_current` | the current evcc or you set, 6 A up to the limit, 0.1 A steps | in the charger, register 21001 |

**The limit exists only in Home Assistant. The charger itself does not know about it.**
The charger only has register 21001. The Anker app shows that register as *max current* in
its **Modbus** section. That value is separate from the max current in the charger's own
settings in the app. On a fresh charger 21001 shows the rated current (32 A on a 22 kW
model), even if the app settings say less.

What Home Assistant does with the limit:

- The *Charging current* slider ends at the limit, and every write to 21001 is capped at the
  limit. evcc writes through this entity, so it cannot go higher either.
- On every poll (default 5 s) the integration reads 21001. If someone else wrote a higher
  value (the Anker app, another Modbus client), it writes the limit back and logs a warning.
- Lowering the limit immediately lowers a higher charging current.

What it cannot do:

- **If Home Assistant is down or the integration is unloaded, nobody enforces the limit.**
  21001 keeps its last value. After the communication timeout (21003) the charger falls back
  to its own settings.
- In read-only mode (way B) the integration writes nothing, so it has no limit entity.

So also set the charger's **own max current in the Anker app** to the same value (e.g.
14 A). That is the limit the hardware keeps on its own. The Home Assistant limit covers
the Modbus side on top of it.

## A. evcc through Home Assistant

### 1. Home Assistant

1. Install this integration and add the charger (*Settings → Devices & services → Add
   integration → Anker SOLIX V1*). Do **not** tick *read only*.
2. Set **Current limit** (`number.anker_v1_current_limit`) to your cap, e.g. 14 A.
3. Set **Communication timeout** (`number.anker_v1_comm_timeout`) to e.g. **120 s** (factory
   default) and leave the integration option **Keep the charger's communication timeout
   alive** on (default). evcc writes the current only when it changes, so Home Assistant
   re-writes it every half timeout. If Home Assistant stops, the charger falls back after
   the timeout.
4. In the Anker app switch off *Solar Charging*, *Load Balancing* and *Auto start*, so that
   evcc decides when to charge.

Entity IDs are fixed English IDs, whatever language Home Assistant uses. The ones evcc
needs:

| evcc field | Entity |
|---|---|
| Charging status | `sensor.anker_v1_charge_state` (A/B/C/F; D counts as C, E and errors as F, the same as the Modbus template) |
| Enabled status | `switch.anker_v1_charging_enabled` |
| Enable switch | `switch.anker_v1_charging_enabled` |
| Maximum current [A] | `number.anker_v1_max_current` (*Charging current*) |
| Power | `sensor.anker_v1_power` |
| Energy | `sensor.anker_v1_total_energy` (kWh, lifetime) |
| L1/L2/L3 current | `sensor.anker_v1_current_l1` / `_l2` / `_l3` |
| L1/L2/L3 voltage | `sensor.anker_v1_voltage_l1` / `_l2` / `_l3` |
| Phase switching | `select.anker_v1_phases_1p3p` (options `1`, `3`) |
| 0.1A current steps | on |

Use `select.anker_v1_phases_1p3p` for evcc, not `select.anker_v1_phase_setting`. The second
one also offers `auto`, which evcc cannot read. A second charger gets the same IDs ending
in `_2`.

### 2. Add the charger in evcc (no script needed)

Pick **one** of these. All three give the same result.

**a) evcc web UI, built-in Home Assistant charger** (easiest)

*Configuration → Add charger → Home Assistant → Charger*:

- **Home Assistant URI**: `http://supervisor/core` when evcc runs as a Home Assistant add-on
  (no login needed). Otherwise use your HA address, e.g. `http://homeassistant.local:8123`;
  evcc then asks you to authorise the HA instance.
- Fill in the entities from the table above. Under *advanced*: power, energy, currents,
  voltages, **Phase switching** and **0.1A current steps** (on).

**b) evcc web UI, user-defined device** (copy and paste)

*Configuration → Add charger → User-defined device*, paste:

```yaml
type: homeassistant
uri: http://supervisor/core          # add-on; otherwise http://<ha>:8123
status: sensor.anker_v1_charge_state
enabled: switch.anker_v1_charging_enabled
enable: switch.anker_v1_charging_enabled
maxcurrent: number.anker_v1_max_current
milliamps: true                     # 0.1 A steps
power: sensor.anker_v1_power
energy: sensor.anker_v1_total_energy
currents:
  - sensor.anker_v1_current_l1
  - sensor.anker_v1_current_l2
  - sensor.anker_v1_current_l3
voltages:
  - sensor.anker_v1_voltage_l1
  - sensor.anker_v1_voltage_l2
  - sensor.anker_v1_voltage_l3
phases: select.anker_v1_phases_1p3p
```

**c) evcc.yaml** (if you configure evcc by file)

```yaml
chargers:
  - name: anker_v1
    type: homeassistant
    # ... same lines as in b), indented

loadpoints:
  - title: Anker SOLIX V1
    charger: anker_v1
    mode: pv
    phases: 0          # automatic 1p/3p switching
    mincurrent: 6
    maxcurrent: 14     # = your current limit
```

### 3. Loadpoint

*Add loadpoint*, pick this charger, set **Phases: automatic**, minimum current 6 A and
maximum = your current limit (e.g. 14 A).

### About the files in `evcc/template/`

You do not need them. evcc cannot load them in normal use; the `--template` option of the
evcc command line is for testing only.

- `anker-solix-v1.yaml` (direct Modbus) is the **draft for a pull request to evcc**, see
  [`evcc/PULL_REQUEST.md`](../evcc/PULL_REQUEST.md). Once evcc accepts it, *Anker SOLIX V1*
  will be listed in the evcc UI. It needs evcc newer than 0.320.0 (the `protocols` field).
- `anker-solix-v1-homeassistant.yaml` only pre-fills evcc's Home Assistant charger with the
  entity IDs above. It will not be submitted; use the Home Assistant charger directly.

## B. evcc directly over Modbus

1. In the Anker app: Modbus TCP on; *Solar Charging*, *Load Balancing* and *Auto start* off;
   give the charger a fixed IP. Set the charger's own max current in the app to your cap.
2. evcc UI: *Configuration → Add charger → User-defined device*, paste the part of
   [`evcc/anker-solix-v1.yaml`](../evcc/anker-solix-v1.yaml) below `type: custom`, with your
   charger's IP instead of `192.168.1.50`. Or add the whole `chargers:` block to `evcc.yaml`.
3. Loadpoint as above (**Phases: automatic**, maximum = your cap). The loadpoint maximum is
   the only limit evcc keeps.
4. Set the charger's communication timeout (register 21003) longer than the evcc watchdog
   (60 s), e.g. 120 s. evcc re-writes the current every 30 s.
5. If Home Assistant should also show the charger, add this integration in **read only**
   mode. That uses the second of the two Modbus connections.

To test the direct Modbus template on a real charger with the evcc command line:

```bash
tools/evcc-modbus-test.sh <charger-ip> [path/to/evcc]
```

It reads the charger, starts at 6 A, sets 10 A, switches to 1 phase and back to 3, runs the
watchdog for 3 minutes and stops. Disable this integration in Home Assistant while it runs
(see the script header for why) and enable it again afterwards.

## Tested

- **Simulator:** Home Assistant 2026.12 and evcc 0.320.0 (add-on). Modes *now*, *minpv* and
  *off*; phases 1 → 3 → 1 switched by evcc; communication timeout kept alive (A by Home
  Assistant, B by evcc's watchdog).
- **Current limit:** a higher charging current is pulled down to the limit, values above it
  are refused, a foreign write of 25 A is set back to the limit, and the limit survives a
  restart.
- **Real charger** (A5191, firmware 1.0.6.6, way A, evcc 0.320.0 add-on): *smart* without
  surplus charges at 6 A on 1 phase, *fast* switches to 3 phases and charges at the current
  limit (14 A, about 9.1 kW); phase currents, power and energy match. Solar surplus control
  (*smart* with sun) is not tested yet.
