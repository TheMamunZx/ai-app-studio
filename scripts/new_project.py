#!/usr/bin/env python3
"""Scaffold a new project workspace from the ai-app-studio skill templates.

Python 3 standard library only. UTF-8 safe.

Creates docs/, src/, tests/ and artifacts/, a README.md, and copies the
ai-app-studio templates (project-brief.yaml, decision-log.md,
delivery-report.md) from .claude/skills/ai-app-studio/templates/ into docs/.

Exits 0 on success, non-zero with a clear error message (no traceback) on
invalid input or if the target directory already exists.
"""

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = ROOT / ".claude" / "skills" / "ai-app-studio" / "templates"
TEMPLATES = ["project-brief.yaml", "decision-log.md", "delivery-report.md"]
SUBDIRS = ["docs", "src", "tests", "artifacts"]

# A drive-letter prefix such as "C:" or "c:".
DRIVE_LETTER_RE = re.compile(r"^[A-Za-z]:")


def die(message: str) -> None:
    """Print a clear error to stderr and exit non-zero without a traceback."""
    print(f"error: {message}", file=sys.stderr)
    sys.exit(1)


def validate_project_name(name: str) -> str:
    """Reject unsafe project names with a clear error and non-zero exit."""
    if name is None or not name.strip():
        die("project name must not be empty")

    stripped = name.strip()
    if stripped in (".", ".."):
        die(f"project name {name!r} is reserved and cannot be used")

    if "/" in name or "\\" in name:
        die(f"project name must not contain path separators (/ or \\\\): {name!r}")

    if DRIVE_LETTER_RE.match(name):
        die(f"project name must not contain a drive letter (e.g. C:): {name!r}")

    # Reject any '..' segment after OS normalization (covers ..\.., foo/../bar, etc.)
    try:
        parts = Path(name).parts
    except (ValueError, TypeError) as exc:
        die(f"invalid project name {name!r}: {exc}")
    if ".." in parts:
        die(f"project name must not attempt path traversal ('..'): {name!r}")

    # Windows does not permit trailing spaces or dots in folder names.
    if stripped != name or name.endswith(" ") or name.endswith("."):
        die(f"project name must not have leading/trailing spaces or dots: {name!r}")

    return name


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scaffold a new project workspace using ai-app-studio templates."
    )
    parser.add_argument("name", help="Project folder name (a single path segment)")
    parser.add_argument(
        "--output",
        default=".",
        help="Parent directory for the new project (default: current directory)",
    )
    args = parser.parse_args()

    name = validate_project_name(args.name)

    try:
        output = Path(args.output)
        if not output.is_absolute():
            output = Path.cwd() / output
        output_resolved = output.resolve()
        target = (output / name).resolve()
    except (OSError, ValueError) as exc:
        die(f"cannot resolve output path: {exc}")

    # Defense in depth: never scaffold outside the requested output directory.
    try:
        target.relative_to(output_resolved)
    except ValueError:
        die(f"project name escapes the output directory (path traversal): {args.name!r}")

    if target.exists():
        die(f"target directory already exists: {target}")

    try:
        for subdir in SUBDIRS:
            (target / subdir).mkdir(parents=True, exist_ok=False)

        readme = target / "README.md"
        readme.write_text(
            f"# {name}\n\nProject scaffolded with ai-app-studio.\n",
            encoding="utf-8",
        )

        docs = target / "docs"
        for template in TEMPLATES:
            source = TEMPLATE_DIR / template
            if not source.is_file():
                die(f"missing template in skill pack: {source}")
            shutil.copy2(source, docs / template)
    except OSError as exc:
        die(f"failed to scaffold project: {exc}")

    print(str(target))
    return 0


if __name__ == "__main__":
    sys.exit(main())
