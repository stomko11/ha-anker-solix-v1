# Anker SOLIX V1 – Modbus TCP register map

Summary of Anker's "Anker SOLIX V1 Smart EV Charger Modbus Protocol" V1.0.0 (30-11-2025), as
used by this integration, the simulator and the evcc template. The document itself is Anker's
and is not redistributed here; get it from Anker support.

**Connection:** Modbus TCP server on port 502 (Ethernet or Wi-Fi), at most **two clients at
the same time**. Enable it in the Anker app: charger → settings → *Integrations* → Modbus TCP.

**Verified on a real charger** (A5191, 22 kW / 32 A, firmware 1.0.6.6, 2026-12-05, `tools/day1-check.py`):

| Question | Answer |
|---|---|
| Read-only block 20000–20100 | **input registers (FC04)** only; holding reads fail |
| Control block 21000–21005 | holding registers (FC03 read, FC06 write) |
| 32-bit word order | high word first (rated power 22000 W) |
| 21001 scaling | amps × 10 (320 = 32 A) |
| 21000 readback | does not keep the command: read 0 for a whole session started by evcc. The integration takes *charging enabled* from its own last start/stop (until unplug), otherwise from PWM / charging |
| 20087 phase mode | 0 while not charging, 1/3 while charging |
| Phase currents 20059–20061 | 0.1 A (document says 0.01 A; 3 × 134 at 9110 W / 225 V) |
| Relay temperatures 20093/94 | 0.1 °C (document says gain 1; 218 = 21.8 °C) |
| CP acquisition voltage 20091 | mV (11742 with no vehicle) |
| Communication timeout 21003 | 120 s out of the box |
| Maximum output current 20039 | 32 (A) on the 22 kW model |
| mDNS | announces `_anker_power._udp`, TXT `pn=A5191 sn=…` → Home Assistant discovers it |
| What resets the communication timeout | still open: `day1-check.py --timeout-test` |
| Alarm list | not in the document; one run showed bit 32 (word 3, bit 0) briefly after power-up |

## Identity (read-only)

| Address | Name | Type | Notes |
|---|---|---|---|
| 20000 | Product number | UINT16 | |
| 20001–20010 | Model name | STRING (10) | A5191GZ2, A5191VZ0, A51913Z0, … |
| 20011–20022 | Serial number | STRING (12) | |
| 20023–20028 | Software version | STRING (6) | |
| 20029–20034 | Hardware version | STRING (6) | |
| 20035 | Rated power | INT32 | W |
| 20037 | Minimum output current | INT32 | unit listed as W in the document |
| 20039 | Maximum output current | INT32 | unit listed as kVA in the document |
| 20041–20052 | Alarm information 1–12 | UINT16 | one bit per alarm |

## Live values (read-only)

| Address | Name | Type | Scale |
|---|---|---|---|
| 20053–20055 | L1/L2/L3-N voltage | UINT16 | ÷10 V |
| 20056–20058 | L1-L2 / L2-L3 / L3-L1 voltage | UINT16 | ÷10 V |
| 20059–20061 | L1/L2/L3 current | UINT16 | ÷10 A (document says ÷100; 134 = 13.4 A on the real charger) |
| 20062/64/66 | L1/L2/L3 active power | UINT32 | W |
| 20068 | Total charging active power | UINT32 | W |
| 20070/72/74 | L1/L2/L3 reactive power | UINT32 | |
| 20076/78/80 | L1/L2/L3 apparent power | UINT32 | |
| 20082 | Current session duration | UINT32 | s |
| 20084 | Current session energy | UINT32 | Wh (no lifetime counter) |
| 20086 | PWM enabled | UINT16 | 0/1 |
| 20087 | Single/three-phase operating mode | UINT16 | 1 single, 3 three |
| 20088 | Charging mode | UINT16 | 0 solar + grid, 1 solar only |
| 20089 | Load balancing enabled | UINT16 | 0/1 |
| 20090 | Solar power balancing enabled | UINT16 | 0/1 |
| 20091 | CP acquisition voltage | UINT16 | |
| 20092 | CP signal status | UINT16 | 0 A, 3/4 B, 5/6 C, 7 error, 8/9 D, 10 E, 11 F |
| 20093/20094 | Relay 1/2 temperature | INT16 | °C |
| 20095 | Boost mode | UINT16 | 0/1 |
| 20096 | LED brightness | UINT16 | % |
| 20097 | Charging status | UINT16 | 0 idle, 1 preparing, 2 charging, 3 charger paused, 4 vehicle paused, 5 completed, 6 reserving, 7 disabled, 8 error |
| 20099 | OCPP connection | UINT16 | 0 no, 1 connecting, 2 connected |
| 20100 | MQTT connection | UINT16 | 0 no, 1 connected |

## Control (read-write, holding registers)

| Address | Name | Values |
|---|---|---|
| 21000 | Charging command | 1 start, 2 stop; reads back 0 once processed (fw 1.0.6.6) |
| 21001 | Maximum current | A × 10 (0–160 / 0–320); below 6 A the charger pauses |
| 21002 | Boost mode | 1 on (for the current session) |
| 21003 | Communication timeout | seconds, > 5 |
| 21004 | reserved | |
| 21005 | Number of charging phases | 0 automatic (charger's own strategy), 1 fixed single-phase, 2 fixed three-phase |

For evcc phase switching only 1 and 2 are used: with 0 the charger's own logic would fight evcc.
