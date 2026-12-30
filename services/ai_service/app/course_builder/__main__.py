from __future__ import annotations

import argparse
import sys

from .pipeline import CoursePipelineError, run_course_pipeline


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.course_builder",
        description="Build draft course seed JSON files from a PDF.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_cmd = subparsers.add_parser("add", help="Process a PDF and create a draft course")
    add_cmd.add_argument("pdf", help="Path to the source PDF file")
    add_cmd.add_argument("--domain", required=True, help="Target role/domain (e.g. 'Data Analyst')")
    add_cmd.add_argument(
        "--ai",
        choices=["manual", "mock", "ollama", "gemini", "groq"],
        default="manual",
        help="AI provider mode (default: manual)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = create_parser()
    args = parser.parse_args(argv)

    if args.command == "add":
        try:
            run_course_pipeline(
                pdf_path=args.pdf,
                domain=args.domain,
                ai_mode=args.ai,
            )
            return 0
        except (CoursePipelineError, FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
