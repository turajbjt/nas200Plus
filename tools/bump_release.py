#!/usr/bin/env python3
"""Auto-increment NAS200+ release version and update documentation.

Updates:
  - VERSION        (increments X.Y.Z -> X.Y.(Z+1), or --minor / --major)
  - README.md      (updates '(currently X.Y.Z)' version reference)
  - CHANGELOG.md   (prepends a dated entry populated from git commits since the last tag)
"""

from __future__ import annotations

import argparse
import datetime
import pathlib
import re
import subprocess
import sys

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_semver(ver: str) -> tuple[int, int, int]:
    m = SEMVER_RE.match(ver.strip())
    if not m:
        raise ValueError(f"VERSION must be semantic X.Y.Z, got {ver!r}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def next_version(current: str, part: str = "patch") -> str:
    major, minor, patch = parse_semver(current)
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"Unknown bump part: {part!r}")


def collect_git_changes(repo_root: pathlib.Path) -> list[str]:
    """Collect commit subjects since the latest v* tag."""
    try:
        last_tag = subprocess.check_output(
            ["git", "-C", str(repo_root), "describe", "--tags", "--abbrev=0", "--match", "v*"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        rev_range = f"{last_tag}..HEAD"
    except (subprocess.CalledProcessError, FileNotFoundError):
        rev_range = "HEAD~5..HEAD"

    try:
        log = subprocess.check_output(
            ["git", "-C", str(repo_root), "log", "--no-merges", "--pretty=format:%s", rev_range],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []

    items = []
    for line in log.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("chore(release):") or line.startswith("Release v"):
            continue
        items.append(line)
    return items


def update_readme(readme_path: pathlib.Path, new_ver: str) -> None:
    if not readme_path.exists():
        return
    text = readme_path.read_text(encoding="utf-8")
    updated = re.sub(
        r"\(currently \d+\.\d+\.\d+\)",
        f"(currently {new_ver})",
        text,
    )
    if updated != text:
        readme_path.write_text(updated, encoding="utf-8")


def update_changelog(
    changelog_path: pathlib.Path,
    new_ver: str,
    notes: list[str],
    date_str: str | None = None,
) -> None:
    if not changelog_path.exists():
        return
    text = changelog_path.read_text(encoding="utf-8")
    header = f"## [{new_ver}]"
    if header in text:
        return

    today = date_str or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    bullets = notes or ["Maintenance, testing, and firmware release update."]
    bullet_block = "\n".join(f"- {item}" for item in bullets)
    entry = (
        f"---\n\n"
        f"## [{new_ver}] (Beta) — {today}\n\n"
        f"### Changed\n"
        f"{bullet_block}\n\n"
    )

    marker = "---\n\n## ["
    if marker in text:
        updated = text.replace(marker, entry + marker, 1)
    else:
        updated = text.rstrip() + "\n\n" + entry
    changelog_path.write_text(updated, encoding="utf-8")


def bump_release(
    repo_root: pathlib.Path,
    part: str = "patch",
    notes: list[str] | None = None,
    dry_run: bool = False,
) -> str:
    ver_file = repo_root / "VERSION"
    current = ver_file.read_text(encoding="utf-8").strip()
    new_ver = next_version(current, part)

    if dry_run:
        return new_ver

    changes = notes if notes else collect_git_changes(repo_root)
    ver_file.write_text(new_ver + "\n", encoding="utf-8")
    update_readme(repo_root / "README.md", new_ver)
    update_changelog(repo_root / "CHANGELOG.md", new_ver, changes)
    return new_ver


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auto-increment NAS200+ release version and docs")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--patch", action="store_const", const="patch", dest="part", help="Increment patch (default)")
    group.add_argument("--minor", action="store_const", const="minor", dest="part", help="Increment minor")
    group.add_argument("--major", action="store_const", const="major", dest="part", help="Increment major")
    parser.set_defaults(part="patch")
    parser.add_argument("--note", action="append", default=[], help="Changelog bullet (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="Print next version without modifying files")
    parser.add_argument("--repo-root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parent.parent)

    args = parser.parse_args(argv)
    new_ver = bump_release(args.repo_root, part=args.part, notes=args.note or None, dry_run=args.dry_run)
    print(new_ver)
    return 0


if __name__ == "__main__":
    sys.exit(main())
