from __future__ import annotations

import argparse
import sys

from ..providers.registry import PROVIDERS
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
        choices=["manual", *PROVIDERS],
        default="manual",
        help="AI provider mode (default: manual, which makes no AI call)",
    )
    add_cmd.add_argument("--title", help="Course title, when the PDF's own title is missing or wrong")
    add_cmd.add_argument("--licence", default="", help="Why we may use this PDF (e.g. 'Own work', 'CC BY 4.0')")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    try:
        run_course_pipeline(args.pdf, args.domain, ai_mode=args.ai, title=args.title, licence=args.licence)
        return 0
    except (CoursePipelineError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
