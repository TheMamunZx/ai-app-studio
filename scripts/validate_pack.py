#!/usr/bin/env python3
"""Validate the ai-app-studio skill pack.

Python 3 standard library only. UTF-8 and Windows CRLF safe.

Checks performed:
  * UTF-8 output is configured so cp1252 Windows terminals cannot crash.
  * Both .claude/skills/ai-app-studio and .agents/skills/ai-app-studio exist
    and are strict file + byte-for-byte content parity with each other.
  * Each copy's SKILL.md has YAML frontmatter (\\r\\n / \\n safe) with
    non-empty name and description.
  * Each copy contains references/INDEX.md, the 9 specialist reference
    modules, and templates/{project-brief.yaml,decision-log.md,delivery-report.md}.
  * skill-manifest.json is valid JSON, module_count == len(internal_modules),
    and every listed module exists in references/.
  * Relative Markdown links in README.md, AGENTS.md, SKILL.md and
    references/*.md resolve (http://, https://, mailto: and pure #anchor
    links are ignored; #fragment is stripped from local paths).
  * Secret pattern scan (sk-, gh[pousr]_, AKIA) across repo text files,
    skipping .git.

Exits 0 on success, non-zero with clear error messages on failure.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = "ai-app-studio"
CLAUDE_DIR = ROOT / ".claude" / "skills" / SKILL
AGENTS_DIR = ROOT / ".agents" / "skills" / SKILL
MANIFEST = ROOT / "skill-manifest.json"

SPECIALIST_MODULES = [
    "android-app-engineer.md",
    "desktop-app-engineer.md",
    "android-architecture-engineer.md",
    "android-performance-engineer.md",
    "android-ai-app-engineer.md",
    "android-voice-engineer.md",
    "human-centered-product-design.md",
    "design-quality-critic.md",
    "product-experience-engineer.md",
]
REFERENCE_FILES = ["INDEX.md"] + SPECIALIST_MODULES
TEMPLATES = ["project-brief.yaml", "decision-log.md", "delivery-report.md"]

SECRET_PATTERNS = [
    (re.compile(r"(?i)sk-[A-Za-z0-9]{20,}"), "sk-"),
    (re.compile(r"(?i)gh[pousr]_[A-Za-z0-9]{20,}"), "gh[pousr]_"),
    (re.compile(r"(?i)AKIA[0-9A-Z]{16}"), "AKIA"),
]

TEXT_SUFFIXES = {
    ".md", ".json", ".yaml", ".yml", ".py", ".toml", ".txt", ".csv",
    ".ts", ".tsx", ".js", ".jsx", ".html", ".css", ".sh", ".ps1",
    ".gitignore", "",
}

MARKDOWN_LINK_RE = re.compile(r"!?\[([^\]]*)\]\s*\(\s*([^)]*?)\s*\)")

errors = []


def fail(message: str) -> None:
    errors.append(message)


def configure_utf8_output() -> None:
    """Best-effort UTF-8 output with replacement so cp1252 terminals never crash."""
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def read_text(path: Path) -> str | None:
    """Return UTF-8 decoded text, or None recording an error."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        fail(f"cannot read {path.relative_to(ROOT)}: {exc}")
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        fail(f"{path.relative_to(ROOT)}: not valid UTF-8 ({exc})")
        return None


def parse_frontmatter(path: Path) -> dict[str, str] | None:
    """Parse --- YAML frontmatter with CRLF/LF-safe line splitting."""
    text = read_text(path)
    if text is None:
        return None
    lines = text.splitlines()  # splits on \\r\\n, \\n and \\r uniformly
    if not lines or lines[0].strip() != "---":
        fail(f"{path.relative_to(ROOT)}: missing opening frontmatter delimiter '---'")
        return None
    close = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            close = index
            break
    if close is None:
        fail(f"{path.relative_to(ROOT)}: missing closing frontmatter delimiter '---'")
        return None
    fields: dict[str, str] = {}
    for line in lines[1:close]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, _, value = stripped.partition(":")
        fields[key.strip()] = value.strip().strip('"').strip("'")
    return fields


def validate_skill_dir(skill_dir: Path, label: str) -> None:
    if not skill_dir.is_dir():
        fail(f"{label}: missing directory {skill_dir.relative_to(ROOT)}")
        return

    skill_md = skill_dir / "SKILL.md"
    fields = parse_frontmatter(skill_md)
    if fields is not None:
        name = fields.get("name", "")
        description = fields.get("description", "")
        if not name:
            fail(f"{label}: SKILL.md frontmatter has empty 'name'")
        if not description:
            fail(f"{label}: SKILL.md frontmatter has empty 'description'")

    references_dir = skill_dir / "references"
    for ref in REFERENCE_FILES:
        if not (references_dir / ref).is_file():
            fail(f"{label}: missing reference {references_dir.joinpath(ref).relative_to(ROOT)}")

    for template in TEMPLATES:
        if not (skill_dir / "templates" / template).is_file():
            fail(f"{label}: missing template {skill_dir.joinpath('templates', template).relative_to(ROOT)}")


def tree_files(base: Path) -> dict[str, Path]:
    """Map relative POSIX path -> file path for every file under base."""
    files: dict[str, Path] = {}
    for path in sorted(base.rglob("*")):
        if path.is_file():
            files[path.relative_to(base).as_posix()] = path
    return files


def validate_parity() -> None:
    if not CLAUDE_DIR.is_dir() or not AGENTS_DIR.is_dir():
        return  # missing-dir errors already reported
    left = tree_files(CLAUDE_DIR)
    right = tree_files(AGENTS_DIR)
    only_left = sorted(set(left) - set(right))
    only_right = sorted(set(right) - set(left))
    for rel in only_left:
        fail(f"parity: only in .claude: {rel}")
    for rel in only_right:
        fail(f"parity: only in .agents: {rel}")
    for rel in sorted(set(left) & set(right)):
        left_bytes = left[rel].read_bytes()
        right_bytes = right[rel].read_bytes()
        if left_bytes != right_bytes:
            fail(f"parity: content differs: {rel}")


def validate_manifest() -> None:
    text = read_text(MANIFEST)
    if text is None:
        return
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"skill-manifest.json: invalid JSON ({exc})")
        return
    if not isinstance(data, dict):
        fail("skill-manifest.json: top level must be an object")
        return
    modules = data.get("internal_modules")
    count = data.get("module_count")
    if not isinstance(modules, list) or not all(isinstance(m, str) for m in modules):
        fail("skill-manifest.json: internal_modules must be a list of strings")
        return
    if count != len(modules):
        fail(f"skill-manifest.json: module_count {count!r} != len(internal_modules) {len(modules)}")
    references_dir = CLAUDE_DIR / "references"
    for module in modules:
        if not (references_dir / module).is_file():
            fail(f"skill-manifest.json: module not found in references/: {module}")


def check_link(source: Path, url: str) -> None:
    scheme = url.lower()
    if scheme.startswith(("http://", "https://", "mailto:")):
        return
    if url == "#" or url.startswith("#"):
        return  # pure anchor link
    local = url.split("#", 1)[0].strip()
    if not local:
        return
    target = (source.parent / local).resolve()
    if not target.exists():
        fail(f"broken link in {source.relative_to(ROOT)}: {url!r} -> {target}")


def validate_links() -> None:
    link_files: list[Path] = [ROOT / "README.md", ROOT / "AGENTS.md"]
    for skill_dir in (CLAUDE_DIR, AGENTS_DIR):
        link_files.append(skill_dir / "SKILL.md")
        if (skill_dir / "references").is_dir():
            link_files.extend(sorted((skill_dir / "references").glob("*.md")))
    for source in link_files:
        text = read_text(source)
        if text is None:
            continue
        for match in MARKDOWN_LINK_RE.finditer(text):
            url = match.group(2).strip()
            # Drop an optional link title: url "title" / url 'title'
            url = url.split()[0] if url.split() else url
            url = url.strip('"').strip("'")
            check_link(source, url)


def scan_secrets() -> None:
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        if ".git" in path.parts:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = read_text(path)
        if text is None:
            continue
        for pattern, name in SECRET_PATTERNS:
            if pattern.search(text):
                fail(f"possible secret pattern ({name}) in {path.relative_to(ROOT)}")
                break


def main() -> int:
    configure_utf8_output()

    validate_skill_dir(CLAUDE_DIR, ".claude")
    validate_skill_dir(AGENTS_DIR, ".agents")
    validate_parity()
    validate_manifest()
    validate_links()
    scan_secrets()

    if errors:
        print("VALIDATION FAILED")
        for error in errors:
            print(f"- {error}")
        return 1
    print("VALIDATION PASSED")
    print(f"Master skill: {SKILL}")
    print(f"Internal references: {len(SPECIALIST_MODULES)} specialist modules + INDEX.md")
    print(f"Skill copies: .claude/skills/{SKILL}, .agents/skills/{SKILL} (byte-for-byte parity)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
