#!/usr/bin/env bash
# Everything a change has to pass, here and on GitHub: bash scripts/check.sh
# No Vibe Key, screen or speech model needed. No keys are pressed.
set -uo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
python="${PYTHON:-.venv/bin/python}"
[ -x "$python" ] || { echo "No $python: run ./install.sh first, or set PYTHON." >&2; exit 2; }
failed=0
bad() { echo "FAILED: $1"; [ -z "${2:-}" ] || printf '%s\n' "$2" | sed 's/^/  /'; failed=1; }

"$python" -m compileall -q src tests tools || bad "Python syntax"
for script in install.sh mumbles; do sh -n "$script" || bad "$script: shell syntax"; done
for script in scripts/*.sh; do bash -n "$script" || bad "$script: shell syntax"; done

# -z: else a name with an accent, a tab or a quote comes in quotes, and the file would be skipped
files() { git ls-files -z --cached --others --exclude-standard | while IFS= read -r -d '' f; do [ -f "$f" ] && printf '%s\0' "$f"; done; }
hits="$(files | xargs -0 grep -nIE '/home/[a-z][a-z0-9_-]+/|/Users/[A-Za-z]' -- | grep -v '^scripts/check.sh:' || true)"
[ -z "$hits" ] || bad "someone's home folder is in the files" "$hits"
# Passwords and keys: only the file and line are shown, never the find itself
looks_like='gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}|glpat-[A-Za-z0-9_-]{20,}|(AKIA|ASIA)[0-9A-Z]{16}'
looks_like+='|sk-[A-Za-z0-9_-]{32,}|xox[abprs]-[A-Za-z0-9-]{10,}|AIza[A-Za-z0-9_-]{35}|hf_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY'
looks_like+='|[a-z]+://[^/[:space:]:@"<>]+:[^/[:space:]@"<>]+@'
hits="$(files | xargs -0 grep -nIE -e "$looks_like" -- | cut -d: -f1,2 | grep -v '^scripts/check.sh:' || true)"
[ -z "$hits" ] || bad "this looks like a password or a key: take it out, and make a new one" "$hits"
hits="$(grep -nE '^[[:space:]-]*uses:' .github/workflows/*.yml | grep -vE '@[0-9a-f]{40}([[:space:]]|$)' || true)"
[ -z "$hits" ] || bad "an action isn't pinned to a commit" "$hits"
hits="$(grep -lE 'actions/checkout' .github/workflows/{tripwire,welcome}.yml || true)"
[ -z "$hits" ] || bad "these run with more rights, so they must never check out code" "$hits"
hits="$(files | xargs -0 -I{} find {} -size +3M || true)"
[ -z "$hits" ] || bad "files over 3 MB" "$hits"

hits="$(files | LC_ALL=C.UTF-8 xargs -0 grep -nIP '[\x{200B}-\x{200F}\x{202A}-\x{202E}\x{2060}-\x{2069}\x{FEFF}]' -- | cut -c1-120 || true)"
[ -z "$hits" ] || bad "invisible characters, which can hide what a line really does" "$hits"
hits="$(files | xargs -0 -I{} find {} -type l || true)"
[ -z "$hits" ] || bad "links to other files" "$hits"

logs="$(mktemp -d)"; trap 'rm -rf "$logs"' EXIT
for test in tests/test_*.py; do
  ( "$python" -W ignore "$test" > "$logs/$(basename "$test")" 2>&1 || touch "$logs/$(basename "$test").failed" ) &
done
wait
for test in tests/test_*.py; do
  log="$logs/$(basename "$test")"
  if [ -e "$log.failed" ]; then bad "$test" "$(tail -40 "$log")"; else echo "ok: $test ($(grep -oE '^Ran [0-9]+ tests?' "$log"))"; fi
done
[ "$failed" = 0 ] && echo "All good."
exit "$failed"
