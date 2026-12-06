# Draft: evcc pull request for the Anker SOLIX V1

Copy `evcc/template/anker-solix-v1.yaml` to `templates/definition/charger/anker-solix-v1.yaml`
in a fork of evcc-io/evcc, run `make docs` and `go test ./charger/ -run TestTemplates/anker`,
then open the PR with the text below. Fill in the results of `tools/evcc-modbus-test.sh` first.

---

**Title:** Anker SOLIX V1 Smart EV Charger: add Modbus template

Adds a template for the Anker SOLIX V1 Smart EV Charger (A5191, 11 kW and 22 kW) using the
plugin system over Modbus TCP. No Go code.

Anker publishes the protocol here:
https://support.ankersolix.com/s/article/Anker-SOLIX-V1-Smart-EV-Charger-Modbus-Protocol

The earlier attempt (#31123) used OCPP. This one uses the local Modbus interface, which the
charger has next to OCPP.

Mapping:

| evcc | register | notes |
|---|---|---|
| status | 20092 CP state (input) | 0 → A, 3/4 → B, 5/6/8/9 → C, otherwise F |
| enabled | 20086 PWM (input) or a CP state with PWM (B2/C2/D2) | not C1, where the car still asks after a stop; 21000 can't be used: the charger does not keep the command, it reads 0 also while charging |
| enable | 21000 (holding) | 1 start, 2 stop |
| maxcurrent / maxcurrentmillis | 21001 (holding) | A × 10, so 0.1 A steps; behind a watchdog (default 60 s) |
| phases1p3p | 21005 (holding) | 1 single-phase, 2 three-phase; 0 (Anker's own automatic) is never written |
| getphases | 21005 | 1 → 1, 2 → 3 (20087 reads 0 while not charging) |
| power | 20068 (input, uint32) | W |
| currents | 20059–20061 (input) | 0.1 A; the document says 0.01 A, the charger reports 0.1 A |
| voltages | 20053–20055 (input) | 0.1 V |

Notes from the real charger (firmware 1.0.6.6) that differ from the document:

- The read-only block 20000–20100 only answers FC04 (input registers); 21000–21005 are holding
  registers.
- Phase currents are 0.1 A, not 0.01 A.
- 21000 reads 0 after a command has been processed, so `enabled` comes from PWM / CP state.
- The communication timeout 21003 is 120 s from the factory; the watchdog re-writes 21001
  within that.
- The charger accepts at most two Modbus TCP clients.

`tos: true` is set because evcc pauses charging itself before switching phases.

Tested:

- [ ] A5191 22 kW, firmware 1.0.6.6, evcc master (`evcc charger`): read, start at 6 A, 10 A,
      1 phase, 3 phases, 3 minutes with heartbeat (watchdog keeps the 120 s timeout from
      tripping), stop — `tools/evcc-modbus-test.sh` in
      https://github.com/stomko11/ha-anker-solix-v1 _(results)_
- [ ] Full loadpoint in PV mode on the same charger _(results)_
- [x] Against a simulator of the register map (same repo), evcc 0.320.0 and master,
      including 13.7 A via maxcurrentmillis
- [x] `go test ./charger/ -run TestTemplates` and `make docs`

I also maintain a local Home Assistant integration for this charger
(https://github.com/stomko11/ha-anker-solix-v1); users with Home Assistant can alternatively
use evcc's Home Assistant charger with it.
