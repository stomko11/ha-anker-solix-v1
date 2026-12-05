# Using the Anker SOLIX V1 with evcc

evcc is configured in YAML (or in its web UI) – there is no XML. Two ways, pick one.

| | **A. Through Home Assistant** (recommended if you run HA) | **B. Directly over Modbus** |
|---|---|---|
| Who talks Modbus to the charger | only Home Assistant | evcc (and HA, if it also reads the charger) |
| Modbus connections used | 1 of 2 | 1–2 of 2 |
| Entities in HA | full set from this integration | only what the evcc integration exposes |
| If Home Assistant is down | evcc cannot control the charger; after the charger's communication timeout it falls back to its own limit | evcc keeps working |
| Phase switching 1p/3p | yes | yes |

## A. evcc through Home Assistant

### 1. Home Assistant

1. Install this integration and add the charger (*Settings → Devices & services → Add
   integration → Anker SOLIX V1*). Do **not** tick *read only*.
2. Entity IDs are fixed English IDs, whatever language Home Assistant uses. The ones evcc
   needs:

   | evcc field | Entity |
   |---|---|
   | Charging status | `sensor.anker_v1_charge_state` (A/B/C/D/E/F) |
   | Enabled status | `switch.anker_v1_charging_enabled` |
   | Enable switch | `switch.anker_v1_charging_enabled` |
   | Maximum current [A] | `number.anker_v1_max_current` (*Charging current*, 0.1 A steps) |
   | Power | `sensor.anker_v1_power` |
   | Energy | `sensor.anker_v1_total_energy` (kWh, lifetime) |
   | L1/L2/L3 current | `sensor.anker_v1_current_l1` / `_l2` / `_l3` |
   | L1/L2/L3 voltage | `sensor.anker_v1_voltage_l1` / `_l2` / `_l3` |
   | Phase switching | `select.anker_v1_phases_1p3p` (options `1`, `3`; the separate `select.anker_v1_phase_setting` also offers `auto` for use in HA, evcc cannot read `auto`) |

   A second charger gets the same IDs ending in `_2`.
3. Set **Communication timeout** (`number.anker_v1_comm_timeout`) to e.g. **120 s** and leave
   the integration option **Keep the charger's communication timeout alive** on (default).
   Home Assistant then re-writes the current every half timeout, because evcc only writes it
   when it changes. If Home Assistant stops, the charger falls back after the timeout.
4. Set **Current limit** (`number.anker_v1_current_limit`) to your cap, e.g. 14 A. The
   charging current cannot go above it, whoever writes it.
5. In the Anker app switch off *Solar Charging* and *Load Balancing*.

### 2. evcc web UI (evcc ≥ 0.3xx)

*Configuration → Add charger → Home Assistant → Charger*:

- **Home Assistant URI**: `http://supervisor/core` when evcc runs as a Home Assistant add-on
  (no login needed), otherwise your HA address, e.g. `http://homeassistant.local:8123`
  (evcc then asks you to authorise the HA instance).
- Fill in the entities from the table above (the UI suggests them). Under *advanced*:
  power, energy, currents, voltages, **Phase switching** `select.anker_v1_phases_1p3p` and
  **0.1A current steps** (on).

Then *Add loadpoint*, pick this charger, **Phases: automatic**, minimum current 6 A,
maximum = your current limit (e.g. 14 A; at most 16 A for 11 kW or 32 A for 22 kW).

### 2b. or evcc.yaml

```yaml
chargers:
  - name: anker_v1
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

loadpoints:
  - title: Anker SOLIX V1
    charger: anker_v1
    mode: pv
    phases: 0          # automatic 1p/3p switching
    mincurrent: 6
    maxcurrent: 16
```

The same as an evcc template (draft for evcc): `evcc/template/anker-solix-v1-homeassistant.yaml`
– only the URI (and for a second charger the prefix `anker_v1_2`) has to be entered.

## B. evcc directly over Modbus

1. In the Anker app: Modbus TCP on, *Solar Charging* and *Load Balancing* off; give the
   charger a fixed IP.
2. evcc UI: *Configuration → Add charger → User-defined device*, paste the part of
   [`evcc/anker-solix-v1.yaml`](../evcc/anker-solix-v1.yaml) below `type: custom`, with your
   charger's IP instead of `192.168.1.50`. Or add the whole `chargers:` block to `evcc.yaml`.
3. Loadpoint as above (**Phases: automatic**).
4. Set the charger's communication timeout (register 21003, or `number.anker_v1_comm_timeout`
   in HA) longer than the evcc watchdog (60 s), e.g. 120 s. evcc re-writes the current every
   30 s.
5. If Home Assistant should also show the charger, add this integration in **read only** mode
   – that is the second of the two Modbus connections.

Template form: `evcc/template/anker-solix-v1.yaml` (draft for evcc, test with
`evcc charger --template evcc/template/anker-solix-v1.yaml --template-type charger`).

## Tested

With the included simulator, Home Assistant 2026.12 and evcc 0.320.0 (add-on): modes *now*,
*minpv* and *off*, phases 1 → 3 → 1 switched by evcc, current limit, communication timeout kept
alive (A by Home Assistant, B by evcc's watchdog). Verification on a real charger is pending.
