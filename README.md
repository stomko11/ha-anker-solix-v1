<img src="custom_components/anker_solix_v1/brand/icon@2x.png" alt="" width="96" align="right">

# Anker SOLIX V1 EV Charger – local Home Assistant integration

Local Modbus TCP integration for the **Anker SOLIX V1 Smart EV Charger** (A5191…): no cloud,
data every 5 seconds, start/stop, current, **1/3-phase switching**, boost. Plus a ready
**evcc** charger (custom config and template) with phase switching, and a simulator to
develop without a charger.

> Status: built against Anker's Modbus protocol V1.0.0 and tested on a real charger (A5191
> 22 kW, firmware 1.0.6.6, see [docs/registers.md](docs/registers.md)) with Home Assistant
> 2026.11 and evcc 0.320: reading, start/stop, current in 0.1 A steps, current limit and
> 1p → 3p switching by evcc. Also tested with the included simulator.

## Before you start

In the Anker app: charger → settings → **Integrations** → enable **Modbus TCP**, and note the
IP address. Give the charger a fixed IP in your router.

The charger accepts **at most two Modbus clients**. If you use evcc and Home Assistant, let
only Home Assistant connect and point evcc at Home Assistant (see [evcc](#evcc)). If evcc
connects directly, add this integration in **read-only** mode. In both cases switch off
*Solar Charging* and *Load Balancing* in the Anker app.

## Home Assistant

<!-- ha-marketplace:exclude-start -->
### Install

[![Open your Home Assistant instance and open this repository in the Marketplace / HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stomko11&repository=ha-anker-solix-v1&category=integration)

- **Home Assistant 2026.11 and newer:** the button opens this repository in *Settings →
  Marketplace* and offers to add it. Then *Install* and restart.
- **Older versions with HACS:** the same button opens it in HACS. Or add it by hand: HACS →
  ⋮ → *Custom repositories*, URL `https://github.com/stomko11/ha-anker-solix-v1`, type
  *Integration*.
- **By hand:** copy `custom_components/anker_solix_v1` to `/config/custom_components/` and
  restart.
<!-- ha-marketplace:exclude-end -->

### Set up

[![Open your Home Assistant instance and start setting up the Anker SOLIX V1 integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=anker_solix_v1)

Chargers announcing `_anker_power._udp` over mDNS show up under *Settings → Devices &
services → Discovered*. Otherwise use the button above, or *Settings → Devices & services →
Add integration → Anker SOLIX V1*:

- **Search the network** – scans the networks Home Assistant is on (or a network you enter)
  for chargers with Modbus TCP enabled, or
- **Enter the address** – IP, port (502) and unit ID (1).


| Entities | |
|---|---|
| Sensors | status, charge state A/B/C/F (for evcc), control pilot, power, current and voltage per phase, line voltages and power per phase (disabled by default), session energy and duration, active phases, relay temperatures, charging mode / load balancing from the app, OCPP and MQTT status, active alarms |
| Binary sensors | vehicle connected, charging, PWM released, boost active, problem |
| Controls (not in read-only mode) | charging on/off, current limit (user cap, e.g. 14 A), charging current (6 A up to the limit, 0.1 A steps), phases (`auto` / `1` / `3`), phases for evcc (`1` / `3`), communication timeout, boost button |

### Current limit and charging current

- **Current limit** (`number.anker_v1_current_limit`, settings) is your cap, e.g. what the
  wiring allows. **It exists only in Home Assistant.** The charger does not know about it.
- **Charging current** (`number.anker_v1_max_current`, register 21001) is what evcc or you set,
  in 0.1 A steps, never above the limit. If anything else (the Anker app, another Modbus
  client) writes a higher value, the integration sets it back to the limit on the next poll.

Register 21001 is the *max current* in the **Modbus** section of the Anker app. It is separate
from the charger's own max current setting in the app, and a fresh charger shows its rated
current there (32 A on a 22 kW model).

While Home Assistant is down nobody enforces the limit, so also set the charger's own max
current in the Anker app to the same value. Details:
[docs/evcc.md – How the current limit works](docs/evcc.md#how-the-current-limit-works).

### Energy (daily / monthly) without an extra meter

The charger only reports the energy of the current session, which restarts for every session.
The integration builds **Total energy** (`sensor.anker_v1_total_energy`, kWh, lifetime) from it:
it adds what each session charges and keeps its value across restarts. Use it

- in the **Energy dashboard** (*Settings → Dashboards → Energy → Add consumption*): daily,
  weekly, monthly and yearly values come from there, or
- with **Utility Meter** helpers (*Settings → Devices & services → Helpers → Utility Meter*,
  source `sensor.anker_v1_total_energy`, cycle *daily* / *monthly*) for separate entities.

It counts from when the integration was added. A session that starts and ends while Home
Assistant is down is not seen.

Options: read-only mode, update interval, keep the communication timeout alive (re-writes the
current every half timeout, on by default). English and Slovak.

## evcc

Two ways, both with 1p/3p phase switching – step-by-step in **[docs/evcc.md](docs/evcc.md)**:

- **Through Home Assistant** (recommended if you run HA): only Home Assistant talks Modbus to
  the charger, so one of the two Modbus slots stays free and the current limit is enforced.
  evcc uses its built-in *Home Assistant* charger with the entities of this integration. As
  an evcc add-on the URI is simply `http://supervisor/core`.
- **Directly over Modbus**: `evcc/anker-solix-v1.yaml` pasted as a user-defined device.

Nothing to install or run in evcc: you add the charger in the evcc UI (or `evcc.yaml`) and
fill in the entity IDs. The files in `evcc/template/` are drafts for a pull request to evcc
and are not needed.

Entity IDs are fixed English IDs (`sensor.anker_v1_charge_state`, `switch.anker_v1_charging_enabled`,
`number.anker_v1_max_current`, `select.anker_v1_phases_1p3p`, …) whatever language HA uses.

## Simulator

```bash
python3 simulator/v1sim.py --port 5020 --rated 16 --phases 3
curl localhost:8299/plug      # car connected; also /unplug /full /hungry /fault /clear /state
```

Point HA or evcc at `<this machine>:5020`. It follows the register map in
[docs/registers.md](docs/registers.md), including the two-client limit, the phase-switch pause
and the communication timeout (`--timeout-mode any|write`).

## Day-one check (real charger)

```bash
pip install "pymodbus>=3.6"
python3 tools/day1-check.py 192.168.1.50            # read-only
python3 tools/day1-check.py 192.168.1.50 --write    # car connected: current, phases, start/stop
python3 tools/day1-check.py 192.168.1.50 --write --timeout-test
```

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install "pymodbus>=3.8" pytest
.venv/bin/python -m pytest -q tests
```

Not affiliated with Anker. MIT licence.
