#!/usr/bin/env python3
"""Offline hardware calibration (DOSSIER.md §14.2–14.3).

    python3 lab/calibrate.py replay <gate2.json>
    python3 lab/calibrate.py discover [--from machine.json | --quantum-loops N]
    python3 lab/calibrate.py plan <machine.json> [--model small] [--not-run-result]

Gate 2 requires both recorded bars in every cell. No command runs a
comparison, approves a configuration or changes an installation.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import calibration_plan as planning
import calibration_records as records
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


def snapshot(path):
    return records.machine(json.loads(path.read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    history = commands.add_parser("replay", help="recompute a historical Gate 2 verdict")
    history.add_argument("archive", type=Path, metavar="gate2.json")
    discover = commands.add_parser("discover", help="report local capabilities or describe a saved machine")
    source = discover.add_mutually_exclusive_group()
    source.add_argument("--from", dest="source", type=Path, metavar="machine.json", help="no local queries")
    source.add_argument("--quantum-loops", type=int, help="existing local cpuprobe calib 2 reading; never runs it")
    plan = commands.add_parser("plan", help="draft one bounded comparison from a saved machine")
    plan.add_argument("machine", type=Path, metavar="machine.json")
    plan.add_argument("--model", choices=planning.FILES, default="small")
    plan.add_argument("--not-run-result", action="store_true", help="emit the separate non-execution result instead")
    args = parser.parse_args()
    try:
        if args.command == "replay":
            report = replay(args.archive.read_bytes())
        elif args.command == "discover":
            if args.source:
                machine = snapshot(args.source)
            else:
                if args.quantum_loops is not None and args.quantum_loops <= 0:
                    parser.error("--quantum-loops must be positive")
                import calibration_discover
                machine = calibration_discover.discover(args.quantum_loops)
            report = planning.describe(machine)
        else:
            report = planning.plan(snapshot(args.machine), args.model)
            if args.not_run_result:
                report = records.not_run(report)
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
