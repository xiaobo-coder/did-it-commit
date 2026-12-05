#!/bin/zsh
# smoke-003: one model at a time, 2 workers; per-model caps sum to USD 11.5 (hard stop 12).
# Published copy: absolute paths of the original run replaced by paths relative to this folder.
# WARNING: this calls hosted models through the `codex` and `claude` CLIs and costs money.
# macOS-specific: pmset (AC power check) and caffeinate (no sleep). Results go to results/<model>-003/ (must not exist).
HERE="$(cd "$(dirname "$0")" && pwd)"
LOG="$HERE/results/run-003.log"
PY=${PY:-python3}
cd /tmp
pmset -g batt | head -1 | grep -q "AC Power" || { echo ABORT not on AC >> "$LOG"; exit 1; }
for spec in haiku:1.5 luna:4.0 sonnet:6.0; do
  a=${spec%%:*}; c=${spec##*:}
  echo "== $a cap $c $(date -u)" >> "$LOG"
  caffeinate -is $PY -I "$HERE/smoke3.py" "$HERE/results/$a-003" --agent $a --cap $c --workers 2 >> "$LOG" 2>&1 || { echo "FAIL $a" >> "$LOG"; exit 1; }
done
echo DONE $(date -u) >> "$LOG"
