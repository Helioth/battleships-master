#!/usr/bin/env bash
# Runs all the tests, side by side. The window tests need xvfb-run and dbus-run-session.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
export PYTHONDONTWRITEBYTECODE=1
logs="$(mktemp -d)"
trap 'rm -rf "$logs"' EXIT

python3 tests/test_engine.py Probabilities >"$logs/probabilities" 2>&1 & jobs=($!)
python3 tests/test_engine.py Volleys Habits OwnShips >"$logs/volleys" 2>&1 & jobs+=($!)
python3 tests/test_engine.py Games.test_whole_games_end >"$logs/games-1" 2>&1 & jobs+=($!)
python3 tests/test_engine.py Games.test_other_games_end >"$logs/games-2" 2>&1 & jobs+=($!)
python3 tests/test_rules_and_scores.py >"$logs/rules-and-scores" 2>&1 & jobs+=($!)
python3 tests/test_database.py >"$logs/database" 2>&1 & jobs+=($!)
python3 tests/test_random_battles.py Library >"$logs/random-library" 2>&1 & jobs+=($!)
python3 tests/test_random_battles.py Law Playing Table >"$logs/random-battles" 2>&1 & jobs+=($!)
python3 tests/test_exchange.py >"$logs/exchange" 2>&1 & jobs+=($!)
python3 tests/test_engine_v1.py >"$logs/engine-v1" 2>&1 & jobs+=($!)
python3 tests/test_install.py >"$logs/install" 2>&1 & jobs+=($!)
python3 tests/test_update.py >"$logs/update" 2>&1 & jobs+=($!)
if command -v xvfb-run >/dev/null 2>&1; then
    xvfb-run -a -s "-screen 0 1366x768x24" python3 tests/window_probe.py >"$logs/window" 2>&1 & jobs+=($!)
    xvfb-run -a -s "-screen 0 1366x768x24" python3 tests/update_probe.py >"$logs/window-update" 2>&1 & jobs+=($!)
else
    echo "xvfb-run is missing: the window is NOT tested"
fi

failed=0
for job in "${jobs[@]}"; do wait "$job" || failed=1; done
for log in "$logs"/*; do echo "== $(basename "$log")"; tail -n 25 "$log"; done
if (( failed )); then echo "FAILED"; else echo "All tests passed"; fi
exit "$failed"
