"""Register map and decoding for the Anker SOLIX V1 Smart EV Charger (Modbus TCP).

Source: "Anker SOLIX V1 Smart EV Charger Modbus Protocol", V1.0.0 (30-11-2025).
Pure Python, no Home Assistant imports: shared by the integration, the simulator and the
day-one check tool.

Notes on the document, verified or to be verified on a real charger:
- 32-bit values are assumed big-endian word order (high word first).
- "Maximum Current Setting" (21001) is listed with unit "W" and gain 10; the comment talks
  about amps. We treat it as amps x 10 (16 A -> 160). CURRENT_SCALE below.
- The register function (holding vs input) is not stated. Verified on a real charger
  (A5191, fw 1.0.6.6): the read-only block 20000-20100 answers only as INPUT registers (FC04),
  the RW block 21000-21005 as holding registers (FC03 read, FC06 write). The client still
  auto-detects the read-only type.
- Verified: 32-bit values high word first; 21001 is A x 10 (320 = 32 A on the 22 kW model);
  20087 reads 0 while no vehicle is charging; relay temperatures are 0.1 degC.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_PORT = 502
DEFAULT_UNIT_ID = 1

# Device model prefix of all supported variants (A5191GZ2, A5191VZ0, A51913Z0, ...)
MODEL_PREFIX = "A5191"

# Blocks read in one request each
IDENT_START, IDENT_COUNT = 20000, 41  # product number .. maximum output current
ALARM_START, ALARM_COUNT = 20041, 12
LIVE_START, LIVE_COUNT = 20053, 48  # 20053 .. 20100
CTRL_START, CTRL_COUNT = 21000, 6  # 21000 .. 21005

# Writable registers
REG_CHARGING_COMMAND = 21000  # 1 start, 2 stop
REG_MAX_CURRENT = 21001  # amps x CURRENT_SCALE
REG_BOOST = 21002  # 1 = on (once per session)
REG_TIMEOUT = 21003  # seconds, > 5
REG_PHASES = 21005  # 0 auto, 1 fixed single, 2 fixed three

CURRENT_SCALE = 10
CMD_START, CMD_STOP = 1, 2
PHASE_AUTO, PHASE_SINGLE, PHASE_THREE = 0, 1, 2
MIN_TIMEOUT = 6
MIN_CHARGE_CURRENT = 6

CP_STATES = {
    0: "A",  # 12 V, no vehicle
    3: "B1",
    4: "B2",  # 9 V, vehicle connected
    5: "C1",
    6: "C2",  # 6 V, charging
    7: "error",
    8: "D1",
    9: "D2",  # 3 V, charging with ventilation
    10: "E",  # 0 V
    11: "F",  # -12 V
}

CP_PWM_ON = (4, 6, 9)  # B2, C2, D2: CP states with PWM, i.e. the charger offers current

CHARGING_STATUS = {
    0: "idle",
    1: "preparing",
    2: "charging",
    3: "charger_paused",
    4: "vehicle_paused",
    5: "completed",
    6: "reserving",
    7: "disabled",
    8: "error",
}

CHARGING_MODE = {0: "solar_grid", 1: "solar_only"}
OCPP_STATUS = {0: "not_connected", 1: "connecting", 2: "connected"}
MQTT_STATUS = {0: "not_connected", 1: "connected"}
# select options: evcc's Home Assistant charger switches phases via a select with options "1" and "3"
PHASE_SETTING = {PHASE_AUTO: "auto", PHASE_SINGLE: "1", PHASE_THREE: "3"}


def iec_state(cp_raw: int | None) -> str | None:
    """IEC 61851 state letter (A/B/C/D/E/F) from the CP signal status register."""
    s = CP_STATES.get(cp_raw) if cp_raw is not None else None
    if s is None:
        return None
    return "F" if s == "error" else s[0]


def evcc_state(cp_raw: int | None) -> str | None:
    """Charge state for evcc: A, B, C or F, the same mapping as the direct Modbus evcc template.

    D (charging with ventilation) counts as charging (C); E, error and unknown codes as F.
    evcc's Home Assistant charger only understands A, B and C, so D and E must not reach it.
    """
    if cp_raw is None:
        return None
    s = iec_state(cp_raw)
    return {"A": "A", "B": "B", "C": "C", "D": "C"}.get(s or "", "F")


def enabled_state(data: dict, commanded: bool | None) -> tuple[bool, bool | None]:
    """Is the charger allowed to charge (evcc's "enabled")? Returns (enabled, commanded).

    Register 21000 does not tell: on the real charger (fw 1.0.6.6) it read "off" for a whole
    session that evcc had started. So:
    - the last start/stop written by Home Assistant (`commanded`), until the car is unplugged,
      because the next car needs a new start;
    - without one (e.g. after a restart): the charger offers current (PWM), the same rule as
      the direct Modbus evcc template.
    """
    if iec_state(data.get("cp_raw")) in ("A", None):
        commanded = None
    if commanded is not None:
        return commanded, commanded
    # the charger offers current: PWM register, or a CP state with PWM (B2, C2, D2). Not C1:
    # the car still asks for current after a stop, the charger no longer offers it.
    return bool(data.get("pwm_enabled")) or data.get("cp_raw") in CP_PWM_ON, None


def u32(regs: list[int], i: int) -> int:
    return (regs[i] << 16) | regs[i + 1]


def s32(regs: list[int], i: int) -> int:
    v = u32(regs, i)
    return v - (1 << 32) if v & 0x80000000 else v


def s16(v: int) -> int:
    return v - 0x10000 if v & 0x8000 else v


def string(regs: list[int]) -> str:
    raw = b"".join(bytes([(r >> 8) & 0xFF, r & 0xFF]) for r in regs)
    return raw.replace(b"\x00", b"").decode("ascii", "replace").strip()


@dataclass
class Identity:
    product_number: int
    model: str
    serial: str
    software: str
    hardware: str
    rated_power_w: int
    min_output_current: int
    max_output_current: int

    @property
    def is_v1(self) -> bool:
        return self.model.upper().startswith(MODEL_PREFIX)


def parse_identity(regs: list[int]) -> Identity:
    """Decode 20000..20040 (IDENT_COUNT registers)."""
    return Identity(
        product_number=regs[0],
        model=string(regs[1:11]),
        serial=string(regs[11:23]),
        software=string(regs[23:29]),
        hardware=string(regs[29:35]),
        rated_power_w=s32(regs, 35),
        min_output_current=s32(regs, 37),
        max_output_current=s32(regs, 39),
    )


def parse_alarms(regs: list[int]) -> list[int]:
    """Active alarm bits as numbers: word n bit b -> n*16 + b (n, b 0-based)."""
    return [w * 16 + b for w, val in enumerate(regs) for b in range(16) if val & (1 << b)]


def parse_live(regs: list[int]) -> dict:
    """Decode 20053..20100 (LIVE_COUNT registers)."""
    o = lambda a: a - LIVE_START  # noqa: E731
    return {
        "voltage_l1": regs[o(20053)] / 10,
        "voltage_l2": regs[o(20054)] / 10,
        "voltage_l3": regs[o(20055)] / 10,
        "voltage_l1_l2": regs[o(20056)] / 10,
        "voltage_l2_l3": regs[o(20057)] / 10,
        "voltage_l3_l1": regs[o(20058)] / 10,
        "current_l1": regs[o(20059)] / CURRENT_SCALE,  # 0.1 A on the real charger (document: 0.01 A)
        "current_l2": regs[o(20060)] / CURRENT_SCALE,  # 0.1 A on the real charger (document: 0.01 A)
        "current_l3": regs[o(20061)] / CURRENT_SCALE,  # 0.1 A on the real charger (document: 0.01 A)
        "power_l1": u32(regs, o(20062)),
        "power_l2": u32(regs, o(20064)),
        "power_l3": u32(regs, o(20066)),
        "power": u32(regs, o(20068)),
        "reactive_l1": u32(regs, o(20070)),
        "reactive_l2": u32(regs, o(20072)),
        "reactive_l3": u32(regs, o(20074)),
        "apparent_l1": u32(regs, o(20076)),
        "apparent_l2": u32(regs, o(20078)),
        "apparent_l3": u32(regs, o(20080)),
        "session_duration": u32(regs, o(20082)),
        "session_energy": u32(regs, o(20084)),  # Wh
        "pwm_enabled": regs[o(20086)] == 1,
        "phase_mode": regs[o(20087)],  # 1 or 3
        "charging_mode": CHARGING_MODE.get(regs[o(20088)]),
        "load_balancing": regs[o(20089)] == 1,
        "solar_balancing": regs[o(20090)] == 1,
        "cp_voltage_raw": regs[o(20091)],  # mV on a real charger (11742 with no vehicle)
        "cp_raw": regs[o(20092)],
        "cp_state": CP_STATES.get(regs[o(20092)]),
        # document says gain 1; a real charger (fw 1.0.6.6) reports 218 at room temperature -> 0.1 degC
        "relay1_temp": s16(regs[o(20093)]) / 10,
        "relay2_temp": s16(regs[o(20094)]) / 10,
        "boost": regs[o(20095)] == 1,
        "led_brightness": regs[o(20096)],
        "status_raw": regs[o(20097)],
        "status": CHARGING_STATUS.get(regs[o(20097)]),
        "ocpp": OCPP_STATUS.get(regs[o(20099)]),
        "mqtt": MQTT_STATUS.get(regs[o(20100)]),
    }


def parse_control(regs: list[int]) -> dict:
    """Decode 21000..21005 (CTRL_COUNT registers)."""
    return {
        "command": regs[0],
        "max_current": regs[1] / CURRENT_SCALE,
        "boost_set": regs[2],
        "timeout": regs[3],
        "phase_setting": PHASE_SETTING.get(regs[5]),
        "phase_setting_raw": regs[5],
    }


class EnergyAccumulator:
    """Lifetime energy (Wh) from the per-session counter 20084, which restarts at 0 for every
    charging session. Adds the increase of the session counter; when it goes down, a new session
    has started and its whole value counts. No separate energy meter needed.

    Limits: energy of a session that starts and ends while nothing polls the charger is not
    seen; a session that continues across a Home Assistant restart is counted correctly
    because the last session value is restored with the total.
    """

    def __init__(self, total_wh: float = 0.0, last_session_wh: float | None = None,
                 last_duration_s: float | None = None) -> None:
        self.total_wh = total_wh
        self.last_session_wh = last_session_wh
        self.last_duration_s = last_duration_s

    def update(self, session_wh: float | None, duration_s: float | None = None) -> float:
        if session_wh is None or session_wh < 0:
            return self.total_wh
        if self.last_session_wh is None:
            # first reading ever: start counting from here, do not book the running session twice
            self.last_session_wh, self.last_duration_s = session_wh, duration_s
            return self.total_wh
        # new session: the counter went down, or the session clock restarted (catches a new
        # session that already passed the old value while nobody was polling)
        new_session = session_wh < self.last_session_wh or (
            duration_s is not None and self.last_duration_s is not None and duration_s < self.last_duration_s)
        self.total_wh += session_wh if new_session else session_wh - self.last_session_wh
        self.last_session_wh, self.last_duration_s = session_wh, duration_s
        return self.total_wh
