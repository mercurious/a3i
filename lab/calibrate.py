#!/usr/bin/env python3
"""python3 lab/calibrate.py replay <gate2.json>

Historical Gate 2 only: meet both recorded bars in every cell. Neither a
safety assessment nor a recommendation for this machine (DOSSIER.md §14.2).
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import gate2_policy

POLICY_VERSION = "gate2-v1"
NOTES = Path(__file__).with_name("gate2-notes.json")


def cross_check(cells, decision, verdict):
    """Compare at the archive's precision, including the identity of each reference."""
    stored = verdict.get("cases") or {}
    matched, mismatches, unchecked = 0, {}, []
    for key, cell in cells.items():
        case = stored.get(key)
        if cell["decision"] == "unknown" or case is None:
            unchecked.append(key)
            continue
        expected = gate2_policy.gate_case(cell)
        differences = [field for field, value in expected.items() if case.get(field) != value]
        if differences:
            mismatches[key] = differences
        else:
            matched += 1
    overall = None
    if decision != "unknown" and isinstance(verdict.get("pass"), bool):
        overall = verdict["pass"] == (decision == "pass")
    return dict(overall_match=overall, matched_cells=matched, mismatches=mismatches,
                unchecked=unchecked, stored_only=sorted(stored.keys() - cells.keys()))


def replay(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        raise ValueError("expected a Gate 2 result with a models object")
    verdict = data.get("verdict") or {}
    cells = dict(gate2_policy.cells(data["models"], verdict.get("bars") or {}))
    counts = Counter(cell["decision"] for cell in cells.values())
    if counts["fail"]:
        decision = "fail"
    elif counts["unknown"] or not cells:
        decision = "unknown"
    else:
        decision = "pass"

    digest = hashlib.sha256(raw).hexdigest()
    notes = json.loads(NOTES.read_bytes()).get(digest)
    historical = dict(decision=decision, total=len(cells), passed=counts["pass"],
                      failed=counts["fail"], unknown=counts["unknown"])
    return dict(input_sha256=digest, policy_version=POLICY_VERSION, pattern=data.get("pattern"),
                run_notes=notes, historical=historical, cells=cells, cross_check=cross_check(cells, decision, verdict))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["replay"])
    parser.add_argument("archive", type=Path, metavar="gate2.json")
    args = parser.parse_args()
    try:
        report = replay(args.archive.read_bytes())
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
