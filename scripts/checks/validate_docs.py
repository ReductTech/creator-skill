#!/usr/bin/env python3
"""Check local links in the CLI documentation without modifying files."""

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from _common import SCRIPTS, emit_result, report_error


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=SCRIPTS.parent,
                        help="documentation root (default: installed CLI)")
    return parser


def validate_docs(directory: Path) -> tuple[bool, str]:
    if not directory.is_dir():
        return False, f"Documentation directory not found: {directory}"
    count = 0
    generated = {'.git', 'node_modules', 'release-build', 'dist', '.npm-cache', '.vite', '.venv',
                 '__pycache__', '.pytest_cache', '_scratchpad', 'coverage', 'playwright-report', 'test-results'}
    for folder, children, files in os.walk(directory):
        children[:] = [name for name in children if name not in generated]
        for filename in files:
            if not filename.endswith('.md'):
                continue
            count += 1
            document = Path(folder) / filename
            for target in re.findall(
                r"\[[^\]]+\]\(([^)]+)\)", document.read_text(encoding="utf-8-sig")
            ):
                if "://" in target or target.startswith("#"):
                    continue
                linked = document.parent / target.split("#", 1)[0]
                if not linked.exists():
                    return False, f"Broken reference in {document}: {target}"
    if not count:
        return False, "No Markdown documents found"
    return True, f"Local links checked in {count} Markdown documents."


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        valid, message = validate_docs(args.directory)
        emit_result({"message": message}, status="passed" if valid else "failed")
        return 0 if valid else 1
    except (OSError, ValueError, RuntimeError) as exc:
        return report_error(exc)


if __name__ == "__main__":
    raise SystemExit(main())
