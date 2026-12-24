"""Breaks the code on purpose and checks that the suite notices.

Run from the repository root: python backend/scripts/mutation.py
Exit code 1 if any mutation survives, so it can gate a scheduled workflow.
"""

import json
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


# A curated set: each one is a guard whose absence would be a real defect. Add to it when a
# new guard is written, rather than trying to cover every line.
def load_mutations() -> list[dict]:
    data = json.loads((Path(__file__).parent / "mutations.json").read_text(encoding="utf-8"))
    return data


MUTATIONS = load_mutations()


def run_tests(paths: tuple[str, ...] | None = None) -> bool:
    command = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"]
    command.extend(paths or [])
    result = subprocess.run(command, cwd=BACKEND, capture_output=True, text=True)
    return result.returncode == 0


def caught_by(paths: tuple[str, ...]) -> bool:
    """True when the mutation is caught. A scoped pass falls back to the whole suite, so a
    survivor is only reported after every test has had its chance."""
    if not run_tests(paths):
        return True
    return not run_tests(None)


def main() -> int:
    only = sys.argv[1] if len(sys.argv) > 1 else None
    selected = [m for m in MUTATIONS if only is None or only in m["name"]]
    if not selected:
        print(f"no mutation matches {only!r}")
        return 1

    if not run_tests(None):
        print("the suite is already failing; fix that before mutating", flush=True)
        return 1

    survivors = []
    for index, entry in enumerate(selected, start=1):
        name = entry["name"]
        relative = entry["file"]
        old = entry["old"]
        new = entry["new"]
        paths = tuple(entry["tests"])
        path = REPO / relative
        original = path.read_text(encoding="utf-8")
        print(f"[{index}/{len(selected)}] {name} ...", end=" ", flush=True)
        if original.count(old) != 1:
            print(f"SKIP (pattern matched {original.count(old)} times)", flush=True)
            survivors.append(name + " (unanchored)")
            continue
        path.write_text(original.replace(old, new), encoding="utf-8")
        try:
            caught = caught_by(paths)
        finally:
            path.write_text(original, encoding="utf-8")
        print("CAUGHT" if caught else "SURVIVED", flush=True)
        if not caught:
            survivors.append(name)

    print(f"\n{len(selected) - len(survivors)}/{len(selected)} caught", flush=True)
    for survivor in survivors:
        print(f"  survivor: {survivor}")
    return 1 if survivors else 0


if __name__ == "__main__":
    raise SystemExit(main())
