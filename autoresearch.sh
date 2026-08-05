#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"
ITERATIONS=${1:-5}
OPENCODE_BIN=${OPENCODE_BIN:-opencode}
PYTHON=.venv/bin/python
HYPOTHESIS_PATH=.demo/hypothesis.txt

fail() {
    printf 'autoresearch: %s\n' "$*" >&2
    exit 1
}

[[ $# -le 1 ]] || fail "usage: $0 [ITERATIONS]"
[[ "$ITERATIONS" =~ ^[1-9][0-9]*$ ]] || fail "ITERATIONS must be a positive integer"
command -v "$OPENCODE_BIN" >/dev/null 2>&1 || fail "OpenCode executable not found: $OPENCODE_BIN"
[[ -x "$PYTHON" ]] || fail "required Python executable not found: $PYTHON"
git rev-parse --show-toplevel >/dev/null 2>&1 || fail "not inside a Git repository"
[[ "$(git rev-parse --show-toplevel)" == "$ROOT" ]] || fail "script must run from its repository root"

initial_head=$(git rev-parse HEAD)
git diff --cached --quiet -- || fail "staged changes are not allowed"
initial_index=$(git write-tree) || fail "could not record the Git index"

assert_git_unchanged() {
    [[ "$(git rev-parse HEAD)" == "$initial_head" ]] || fail "OpenCode changed HEAD"
    git diff --cached --quiet -- || fail "OpenCode created staged changes"
    [[ "$(git write-tree)" == "$initial_index" ]] || fail "OpenCode changed the Git index"
}

check_allowed_changes() {
    local violations
    violations=$($PYTHON - <<'PY'
import subprocess

raw = subprocess.check_output(
    ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"]
)
entries = raw.split(b"\0")
violations = []
i = 0
while i < len(entries):
    entry = entries[i]
    if not entry:
        i += 1
        continue
    status = entry[:2].decode("ascii", "replace")
    path = entry[3:].decode("utf-8", "surrogateescape")
    if path not in {"solution.py", "results.tsv"}:
        violations.append(f"{status} {path}")
    if "R" in status or "C" in status:
        i += 1
        if i < len(entries) and entries[i]:
            old_path = entries[i].decode("utf-8", "surrogateescape")
            if old_path not in {"solution.py", "results.tsv"}:
                violations.append(f"source {old_path}")
    i += 1
print("\n".join(violations))
PY
) || fail "could not inspect Git status"
    [[ -z "$violations" ]] || fail "project has changes outside solution.py/results.tsv:"$'\n'"$violations"
}

# Print: row-count, best accuracy, last accuracy. This parser intentionally does
# not import runner.py or solution.py.
ledger_state() {
    local path=${1:-results.tsv}
    $PYTHON - "$path" <<'PY'
import math
from pathlib import Path
import sys

path = Path(sys.argv[1])
try:
    text = path.read_text(encoding="utf-8")
except (OSError, UnicodeError) as exc:
    raise SystemExit(f"invalid results ledger: {exc}")
lines = text.splitlines()
header = "experiment\taccuracy\tcorrect\ttotal\tnote"
if not lines or lines[0] != header:
    raise SystemExit("invalid results ledger header")
accuracies = []
for expected, line in enumerate(lines[1:], 1):
    fields = line.split("\t")
    if len(fields) != 5 or not fields[4].strip():
        raise SystemExit("invalid results ledger row")
    try:
        number = int(fields[0])
        accuracy = float(fields[1])
        correct = int(fields[2])
        total = int(fields[3])
    except ValueError:
        raise SystemExit("invalid results ledger row")
    if (
        number != expected
        or not math.isfinite(accuracy)
        or not 0.0 <= accuracy <= 1.0
        or total <= 0
        or not 0 <= correct <= total
        or fields[1] != f"{correct / total:.4f}"
    ):
        raise SystemExit("invalid results ledger row")
    accuracies.append(accuracy)
best = max(accuracies, default=-1.0)
last = accuracies[-1] if accuracies else -1.0
print(len(accuracies), repr(best), repr(last))
PY
}

validate_append() {
    local before=$1
    local after=$2
    local expected_rows=$3
    local expected_note=$4
    $PYTHON - "$before" "$after" "$expected_rows" "$expected_note" <<'PY'
from pathlib import Path
import sys

before = Path(sys.argv[1]).read_bytes()
after = Path(sys.argv[2]).read_bytes()
expected_rows = int(sys.argv[3])
expected_note = sys.argv[4].replace("\t", " ").replace("\n", " ")
if not after.startswith(before):
    raise SystemExit("prior ledger bytes changed")
appended = after[len(before):]
if not appended or appended.count(b"\n") != 1 or not appended.endswith(b"\n"):
    raise SystemExit("ledger did not receive exactly one complete row")
try:
    fields = appended[:-1].decode("utf-8").split("\t")
except UnicodeError:
    raise SystemExit("appended ledger row is not UTF-8")
if len(fields) != 5 or fields[0] != str(expected_rows + 1) or fields[4] != expected_note:
    raise SystemExit("appended ledger row does not match the trial")
PY
}

read_hypothesis() {
    $PYTHON - "$HYPOTHESIS_PATH" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
try:
    text = path.read_text(encoding="utf-8")
except (OSError, UnicodeError):
    raise SystemExit("missing or invalid hypothesis file")
lines = text.splitlines()
if len(lines) != 1 or not lines[0].strip() or "\x00" in lines[0]:
    raise SystemExit("hypothesis file must contain exactly one nonblank line")
print(lines[0])
PY
}

snapshot_dir=$(mktemp -d "${TMPDIR:-/tmp}/autoresearch.XXXXXX")
solution_snapshot=$snapshot_dir/solution.py
ledger_snapshot=$snapshot_dir/results.tsv
candidate_snapshot=$snapshot_dir/candidate.py
transaction_active=0

rollback_transaction() {
    if (( transaction_active )); then
        cp "$solution_snapshot" solution.py
        cp "$ledger_snapshot" results.tsv
        # OpenCode is forbidden to stage files; restore the recorded index if it did.
        git read-tree "$initial_index" >/dev/null 2>&1 || true
        transaction_active=0
    fi
}

on_exit() {
    local status=$?
    trap - EXIT INT TERM HUP
    rollback_transaction
    rm -rf "$snapshot_dir"
    exit "$status"
}

on_signal() {
    local signal=$1
    printf 'autoresearch: interrupted by %s\n' "$signal" >&2
    exit 1
}

trap on_exit EXIT
trap 'on_signal INT' INT
trap 'on_signal TERM' TERM
trap 'on_signal HUP' HUP

begin_transaction() {
    cp solution.py "$solution_snapshot"
    cp results.tsv "$ledger_snapshot"
    transaction_active=1
}

check_allowed_changes
assert_git_unchanged
read -r rows best last < <(ledger_state) || fail "invalid results ledger"
if (( rows == 0 )); then
    git diff --quiet HEAD -- solution.py || fail "empty ledger requires solution.py to match HEAD"
    git diff --quiet HEAD -- results.tsv || fail "empty ledger requires results.tsv to match HEAD"

    begin_transaction
    printf 'autoresearch: recording unchanged baseline\n'
    baseline_note="hypothesis: unchanged control baseline"
    baseline_status=0
    ./experiment.sh "$baseline_note" || baseline_status=$?
    assert_git_unchanged
    (( baseline_status == 0 )) || fail "baseline evaluation exited with status $baseline_status"
    check_allowed_changes
    cmp -s "$solution_snapshot" solution.py || fail "baseline evaluation changed solution.py"
    validate_append "$ledger_snapshot" results.tsv "$rows" "$baseline_note" \
        || fail "baseline did not append exactly one valid ledger row"
    read -r rows best last < <(ledger_state) || fail "baseline produced an invalid results ledger"
    (( rows == 1 )) || fail "baseline must add exactly one ledger row"
    # Once this flag clears, both the baseline row and unchanged solution are durable.
    transaction_active=0
fi

mkdir -p .demo
for (( iteration = 1; iteration <= ITERATIONS; iteration++ )); do
    begin_transaction
    read -r before_rows prior_best ignored < <(ledger_state "$ledger_snapshot") \
        || fail "invalid results ledger before trial $iteration"
    rm -f "$HYPOTHESIS_PATH"

    printf 'autoresearch: trial %d/%d (best %.4f)\n' "$iteration" "$ITERATIONS" "$prior_best"
    opencode_status=0
    "$OPENCODE_BIN" run --dir "$ROOT" \
        "Follow AGENTS.md and program.md. Formulate exactly one hypothesis, write it as one nonblank line to .demo/hypothesis.txt, rewrite solution.py once, and stop without running any evaluation command." \
        || opencode_status=$?
    assert_git_unchanged
    (( opencode_status == 0 )) || fail "OpenCode trial $iteration exited with status $opencode_status"

    check_allowed_changes
    cmp -s "$ledger_snapshot" results.tsv \
        || fail "OpenCode trial $iteration changed results.tsv"
    ! cmp -s "$solution_snapshot" solution.py \
        || fail "OpenCode trial $iteration did not change solution.py"
    hypothesis=$(read_hypothesis) \
        || fail "OpenCode trial $iteration must write one nonblank hypothesis line"
    cp solution.py "$candidate_snapshot"

    experiment_status=0
    ./experiment.sh "$hypothesis" || experiment_status=$?
    assert_git_unchanged
    (( experiment_status == 0 )) \
        || fail "trial $iteration evaluation exited with status $experiment_status"

    check_allowed_changes
    cmp -s "$candidate_snapshot" solution.py \
        || fail "trial $iteration evaluation changed solution.py"
    validate_append "$ledger_snapshot" results.tsv "$before_rows" "$hypothesis" \
        || fail "trial $iteration did not append exactly one valid ledger row"
    read -r after_rows after_best new_score < <(ledger_state) \
        || fail "trial $iteration produced an invalid results ledger"
    (( after_rows == before_rows + 1 )) \
        || fail "trial $iteration must add exactly one results.tsv row (before=$before_rows after=$after_rows)"

    if $PYTHON - "$new_score" "$prior_best" <<'PY'
import sys
raise SystemExit(0 if float(sys.argv[1]) > float(sys.argv[2]) else 1)
PY
    then
        printf 'autoresearch: trial %d keep (%.4f > %.4f)\n' "$iteration" "$new_score" "$prior_best"
    else
        cp "$solution_snapshot" solution.py
        printf 'autoresearch: trial %d revert (%.4f <= %.4f); ledger retained\n' "$iteration" "$new_score" "$prior_best"
    fi
    # Clearing the transaction only after selection makes the valid row and its
    # selected solution durable together. Any earlier exit restores both.
    transaction_active=0
done
