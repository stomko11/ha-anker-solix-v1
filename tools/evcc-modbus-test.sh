#!/bin/bash
# Tests the direct Modbus evcc template (evcc/template/anker-solix-v1.yaml) on a real charger
# with the evcc command line, before it goes to evcc as a pull request.
#
#   tools/evcc-modbus-test.sh <charger-ip> [path/to/evcc]      (PORT=5020 for the simulator)
#
# Before you start:
#   - car plugged in and willing to charge
#   - in your running evcc, set the Anker loadpoint to "off", so it does not interfere
#   - in Home Assistant, DISABLE the Anker SOLIX V1 integration (Settings -> Devices & services
#     -> Anker SOLIX V1 -> three dots -> Disable). Otherwise HA re-writes the current every 60 s,
#     which hides whether evcc's watchdog works, and HA plus the heartbeat run plus a read would
#     be three Modbus clients (the charger accepts two). Enable it again afterwards.
#   - set the charger's communication timeout (21003) to 120 s if you changed it (factory value)
#
# What it does: read, start at 6 A, 10 A, 1 phase, 3 phases, then a 3-minute heartbeat run
# (the watchdog keeps re-writing the current, the charger's 120 s communication timeout must
# not trip), then stop. Prints what evcc reads after every step.

set -u
IP="${1:?usage: $0 <charger-ip> [evcc binary]}"
EVCC="${2:-evcc}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

cat > "$WORK/evcc.yaml" <<EOF
chargers:
  - name: anker_v1
    type: template
    template: anker-solix-v1
    modbus: tcpip
    host: $IP
    port: ${PORT:-502}
    id: 1
EOF

run() { "$EVCC" --ignore-db --database "$WORK/x.db" -c "$WORK/evcc.yaml" \
          --template "$ROOT/evcc/template/anker-solix-v1.yaml" --template-type charger charger "$@" 2>&1; }
show() { run | grep -E "Power:|Current L1|Voltage L1|Charge status|Enabled|Phases|rror" | sed 's/  */ /g'; }
step() { echo; echo "== $1"; }
ask() { [ -t 0 ] && read -r -p "   $1 [enter] " _; return 0; }

step "1. read only (expect status B, enabled false)"
show
ask "matches the Anker app?"

step "2. start at 6 A (expect status C within ~10 s, enabled true, ~6 A per phase)"
run -i 6 >/dev/null; run -e >/dev/null; sleep 15
show

step "3. 10 A (expect ~10 A per phase)"
run -i 10 >/dev/null; sleep 15
show

step "4. 1 phase (charger pauses, then ~10 A on L1 only, phases 1)"
run -p 1 >/dev/null; sleep 45
show

step "5. back to 3 phases (pause, then ~10 A on all three)"
run -p 3 >/dev/null; sleep 45
show

step "6. watchdog: 3 minutes with heartbeat at 8 A (charging must not drop)"
"$EVCC" --ignore-db --database "$WORK/x.db" -c "$WORK/evcc.yaml" \
  --template "$ROOT/evcc/template/anker-solix-v1.yaml" --template-type charger charger -i 8 --heartbeat >/dev/null 2>&1 &
HB=$!
for t in 60 120 180; do sleep 60; echo "   after ${t} s:"; show; done
kill "$HB" 2>/dev/null; wait "$HB" 2>/dev/null

step "7. stop (expect enabled false, power 0)"
run -d >/dev/null; sleep 10
show

echo
echo "Done. Enable the Anker SOLIX V1 integration in Home Assistant again and set the Anker"
echo "loadpoint in evcc back to its usual mode."
