#!/usr/bin/env python3
"""Stable JSON CLI. Translation is supplied by the active Codex model."""
import argparse
import json
import sys
from pathlib import Path

import pymupdf

from layoutpdf import VERSION
from layoutpdf.contracts import Failure, issue, require, validate
from layoutpdf.extract import font_pair, prepare
from layoutpdf.pipeline import build, correct, deliver, load_job, merge, review
from layoutpdf.inspection import compact_result, inspect_document


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument("--verbose", action="store_true", help="Print complete records instead of compact summaries")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    prep = sub.add_parser("prepare")
    prep.add_argument("input")
    prep.add_argument("job")
    prep.add_argument("--target-language", default="zh-CN")
    prep.add_argument("--font")
    prep.add_argument("--bold-font")
    for name in ("inspect", "validate", "merge", "correct", "build", "review", "deliver"):
        command = sub.add_parser(name)
        command.add_argument("job")
        if name == "inspect":
            command.add_argument("--pages", help="Comma-separated one-based pages; includes their paragraph text")
        if name in {"merge", "correct"}:
            command.add_argument("batch")
        if name == "validate":
            command.add_argument("--translated", action="store_true")
        if name == "build":
            command.add_argument("--preflight", action="store_true")
            command.add_argument("--review", action="store_true", help="Prepare focused evidence after a successful build")
            command.add_argument("--layout-mode", choices=["balanced", "source"], default="balanced")
        if name == "review":
            command.add_argument("--full", action="store_true", help="Render every page in both PDFs at both resolutions")
            command.add_argument("--status", choices=["passed", "failed"])
            command.add_argument("--notes")
            command.add_argument("--evidence-hash")
            command.add_argument("--output", help="Deliver after recording a passing visual review")
        if name == "deliver":
            command.add_argument("output")
    return p


def main():
    # PyMuPDF prints informational messages during table detection.
    pymupdf.set_messages(stream=sys.stderr)
    cli = parser()
    args = cli.parse_args()
    if args.command == "review":
        if args.output and args.status != "passed":
            cli.error("--output requires --status passed with notes and a current evidence hash")
        if args.full and args.status:
            cli.error("render --full first and inspect its evidence before recording a decision")
    try:
        if args.command == "doctor":
            result = dict(version=VERSION, engine="native-vector-v1", pymupdf=pymupdf.VersionBind, fonts=font_pair())
        elif args.command == "prepare":
            doc = prepare(args.input, args.job, args.target_language, args.font, args.bold_font)
            require(validate(doc, job=Path(args.job)))
            require(doc["diagnostics"])
            result = dict(job=str(Path(args.job).resolve()), paragraphs=len(doc["paragraphs"]),
                          formulas=len(doc["assets"]), diagnostics=doc["diagnostics"],
                          page_map=inspect_document(doc)["page_map"])
        elif args.command == "inspect":
            _, doc = load_job(args.job)
            pages = [int(x) for x in args.pages.split(",")] if args.pages else None
            result = inspect_document(doc, pages)
        elif args.command == "validate":
            _, doc = load_job(args.job, args.translated)
            require(doc["diagnostics"])
            result = dict(paragraphs=len(doc["paragraphs"]), diagnostics=[])
        elif args.command in {"merge", "correct"}:
            result = (merge if args.command == "merge" else correct)(args.job, args.batch)
        elif args.command == "build":
            result = build(args.job, args.preflight, args.layout_mode)
            if args.review and result["ok"]:
                result["review"] = review(args.job)
        elif args.command == "review":
            result = review(args.job, args.status, args.notes, args.evidence_hash, args.full)
            if args.output:
                result.update(deliver(args.job, args.output))
        else:
            result = deliver(args.job, args.output)
        result = dict(command=args.command, ok=True) | result
        print(json.dumps(result if args.verbose else compact_result(result), ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    except Failure as exc:
        failure = dict(ok=False, command=args.command, diagnostics=exc.diagnostics)
        print(json.dumps(failure if args.verbose else compact_result(failure), ensure_ascii=False, indent=2))
        return 1
    except Exception as exc:
        print(json.dumps(dict(ok=False, command=args.command, diagnostics=[issue("runtime/error", args.command,
              {"reason": str(exc)}, ["inspect the input and runtime; retain the job for recovery"])]), ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
