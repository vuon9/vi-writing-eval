#!/usr/bin/env python3
"""Blind a run, print the structural result, and audit an agent's quality scores.

Countable checks are decided here, from the draw stored on the run. The agent
scores only the writing items. `audit` keeps a writing score above zero only
when its quote is in the completion, then recomputes strict pass and nuance.
"""

import argparse
import json
import sys
from pathlib import Path

from scoring import (
    SuiteError,
    audit_scores,
    bind_run,
    mechanical_report,
    render_rubric,
    verdict_delta,
)


def load_json_file(file_path: Path) -> dict:
    try:
        return json.loads(file_path.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"Error reading {file_path}: {exc}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as exc:
        print(f"Error parsing JSON in {file_path}: {exc}", file=sys.stderr)
        sys.exit(1)


def make_blind_payload(run_data: dict) -> dict:
    """Strip model and provider identity. Keep the draw: the question is not a secret."""
    return {
        "run_id": run_data.get("run_id"),
        "suite": run_data.get("suite"),
        "draw": run_data.get("draw"),
        "outputs": [
            {
                "test_id": item.get("test_id"),
                "title": item.get("title"),
                "prompt": item.get("prompt"),
                "completion": item.get("completion"),
            }
            for item in run_data.get("outputs", [])
        ],
    }


def cmd_blind(args):
    run_file = Path(args.run_file)
    if not run_file.is_file():
        print(f"Error: Run file not found at {run_file}", file=sys.stderr)
        sys.exit(1)
    blinded = make_blind_payload(load_json_file(run_file))
    text = json.dumps(blinded, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"Saved blinded payload to: {args.output}")
    else:
        print(text, end="")


def cmd_verify(args):
    run_file = Path(args.run_file)
    if not run_file.is_file():
        print(f"Error: Run file not found at {run_file}", file=sys.stderr)
        sys.exit(1)
    run = load_json_file(run_file)
    try:
        report = mechanical_report(run)
    except SuiteError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"Structural checks for: {run.get('run_id')}\n")
    for test_id, rows in report.items():
        print(f"[{test_id}]")
        for row in rows:
            mark = "PASS" if row["ok"] else "FAIL"
            print(f"  - {row['rule']}: {mark} ({row['detail']})")
        print()


def cmd_rubric(args):
    run_file = Path(args.run_file)
    if not run_file.is_file():
        print(f"Error: Run file not found at {run_file}", file=sys.stderr)
        sys.exit(1)
    run = load_json_file(run_file)
    try:
        suite, round_id = bind_run(run)
    except SuiteError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    asked = {item.get("test_id"): item for item in run.get("outputs") or []}
    # The prompt the model saw wins over a regenerated one.
    for test in suite["tests"]:
        output = asked.get(test["id"])
        if output and output.get("prompt"):
            test["prompt"] = output["prompt"]
    print(f"Round: {round_id}\n")
    print(render_rubric(suite), end="")


def cmd_audit(args):
    run_file = Path(args.run_file)
    scores_file = Path(args.scores_file)
    if not run_file.is_file() or not scores_file.is_file():
        print("Error: run file and scores file must exist", file=sys.stderr)
        sys.exit(1)
    try:
        audited = audit_scores(load_json_file(run_file), load_json_file(scores_file))
    except SuiteError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    text = json.dumps(audited, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(
            f"Audited {audited['strict_pass_count']} strict, "
            f"nuance {audited['nuance_score']}% "
            f"({audited['points_awarded']}/{audited['points_possible']}). "
            f"Wrote {args.output}"
        )
    else:
        print(text, end="")
    if args.check:
        delta = verdict_delta(load_json_file(scores_file), audited)
        if delta:
            print("Scores file disagrees with the audit:", file=sys.stderr)
            for line in delta:
                print(f"  - {line}", file=sys.stderr)
            sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Judge Vietnamese writing benchmark results.")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    blind_parser = subparsers.add_parser("blind", help="Output a payload with model identity removed")
    blind_parser.add_argument("run_file")
    blind_parser.add_argument("--output", "-o")

    verify_parser = subparsers.add_parser("verify", help="Run structural checks for the run's draw")
    verify_parser.add_argument("run_file")

    rubric_parser = subparsers.add_parser("rubric", help="Print the writing anchors for this draw")
    rubric_parser.add_argument("run_file")

    audit_parser = subparsers.add_parser("audit", help="Apply structure, quote check, and recompute totals")
    audit_parser.add_argument("run_file")
    audit_parser.add_argument("scores_file", help="Agent scores. Quality items are read; structural items are overwritten.")
    audit_parser.add_argument("--output", "-o")
    audit_parser.add_argument("--check", action="store_true", help="Exit 1 if the scores file is not already the audited verdict")

    args = parser.parse_args()
    if args.subcommand == "blind":
        cmd_blind(args)
    elif args.subcommand == "verify":
        cmd_verify(args)
    elif args.subcommand == "rubric":
        cmd_rubric(args)
    elif args.subcommand == "audit":
        cmd_audit(args)


if __name__ == "__main__":
    main()
