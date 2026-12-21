#!/usr/bin/env python3
"""Hardware calibration (DOSSIER.md §14.2–14.6).

    python3 lab/calibrate.py replay <gate2.json, C3 run directory or evidence.json>
    python3 lab/calibrate.py export <gate2.json, C3 run directory or machine.json>
    python3 lab/calibrate.py discover [--from machine.json | --quantum-loops N]
    python3 lab/calibrate.py plan machine.json [--model small] [--change budget] [--not-run-result]
    python3 lab/calibrate.py run [--model small] [--change budget] [--label LABEL]
    python3 lab/calibrate.py profile lab/results/calibration/LABEL
    python3 lab/calibrate.py apply PROFILE [--check]
    python3 lab/calibrate.py rollback [--check]
    python3 lab/calibrate.py revalidate

Only run starts a comparison: it discovers, plans and starts at once.
Applying or undoing a local profile is a separate terminal decision.
--check previews it without making changes.
Export prints the entire public record locally; nothing sends or applies it.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import calibration_history as historical
import calibration_log as journal
import calibration_plan as planning
import calibration_records as records
import gate2_policy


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
    data = journal.decode(raw)
    if isinstance(data, dict) and "schema" in data:
        import calibration_export
        return calibration_export.review(data)
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        raise ValueError("expected a Gate 2 result or public calibration evidence")
    verdict = data.get("verdict") or {}
    summary, cells = historical.score(data["models"], verdict.get("bars") or {})
    digest = hashlib.sha256(raw).hexdigest()
    notes = json.loads(historical.NOTES.read_bytes()).get(digest)
    return dict(input_sha256=digest, policy_version=historical.POLICY_VERSION, pattern=data.get("pattern"),
                run_notes=notes, historical=summary, cells=cells,
                cross_check=cross_check(cells, summary["decision"], verdict))


def snapshot(path):
    return records.machine(json.loads(path.read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    history = commands.add_parser("replay", help="recompute Gate 2, C3 or public evidence offline")
    history.add_argument("archive", type=Path, metavar="FILE_OR_DIRECTORY")
    export = commands.add_parser("export", help="print the complete public projection locally; no upload")
    export.add_argument("source", type=Path, metavar="FILE_OR_DIRECTORY")
    export.add_argument("--model", choices=planning.FILES, help="machine input only: plan this model")
    export.add_argument("--change", choices=planning.CHANGES, action="append", help="machine input only: one contrast")
    discover = commands.add_parser("discover", help="report local capabilities or describe a saved machine")
    source = discover.add_mutually_exclusive_group()
    source.add_argument("--from", dest="source", type=Path, metavar="machine.json", help="no local queries")
    source.add_argument("--quantum-loops", type=int, help="existing local cpuprobe calib 2 reading; never runs it")
    plan = commands.add_parser("plan", help="draft one bounded comparison from a saved machine")
    plan.add_argument("machine", type=Path, metavar="machine.json")
    plan.add_argument("--model", choices=planning.FILES, default="small")
    plan.add_argument("--change", choices=planning.CHANGES, action="append", help="exactly one contrast (default budget)")
    plan.add_argument("--not-run-result", action="store_true", help="emit the separate non-execution result instead")
    live = commands.add_parser("run", help="discover, plan and run one comparison on this machine")
    live.add_argument("--model", choices=planning.FILES, default="small")
    live.add_argument("--change", choices=planning.CHANGES, default="budget")
    live.add_argument("--label", help="new directory name under lab/results/calibration (default model-change-time)")
    profile = commands.add_parser("profile", help="derive one local delta from a qualifying C3 run offline")
    profile.add_argument("run", type=Path, metavar="RUN_DIRECTORY")
    apply = commands.add_parser("apply", help="review, approve and verify a qualified local profile")
    apply.add_argument("profile", type=Path, metavar="PROFILE")
    rollback = commands.add_parser("rollback", help="remove the managed settings, including after interruption")
    for action in (apply, rollback):
        action.add_argument("--check", action="store_true", help="preview the exact change; no writes or restarts")
    commands.add_parser("revalidate", help="check activated evidence and current compatibility without a restart")
    args = parser.parse_args()
    try:
        if args.command in ("plan", "export") and args.change and len(args.change) != 1:
            parser.error("one change per plan")
        if args.command == "export":
            import calibration_export
            report = calibration_export.export(args.source, args.model, args.change[0] if args.change else None)
        elif args.command in ("profile", "apply", "rollback", "revalidate"):
            import calibration_install
            report = calibration_install.command(args)
        elif args.command == "run":
            from calibration_run import run_comparison
            report = run_comparison(args.model, args.change, args.label)
        elif args.command == "replay":
            if args.archive.is_dir():
                report = journal.replay(args.archive)
            else:
                report = replay(journal.read_bytes(args.archive))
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
            report = planning.plan(snapshot(args.machine), args.model, (args.change or ["budget"])[0])
            if args.not_run_result:
                report = records.not_run(report)
        if args.command != "run":  # run reports in a line; result.json has the rest
            print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        if (args.command == "run" and report["outcome"] != "complete") or report.get("matches") is False:
            raise SystemExit(1)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
