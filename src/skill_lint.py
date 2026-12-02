"""Lint the skill folders: check each SKILL.md against the skill rules.

Rules, per folder under SKILLS_DIR:
  - SKILL.md exists and has a frontmatter block.
  - name equals the folder name, in lowercase letters, digits and hyphens.
  - description is not empty and has at most 1024 characters.
  - SKILL.md has at most 500 lines.
  - every file linked in SKILL.md exists. A link is a markdown link to a
    relative path, or an inline code span that starts with references/,
    scripts/ or assets/. Fenced code blocks are skipped.

Usage: py -3 src/skill_lint.py [SKILLS_DIR]    (default: skills/ in this repo)
Exit code 0 = clean, 1 = findings, 2 = bad input.
"""
import re
import sys
from pathlib import Path

MAX_DESC = 1024
MAX_LINES = 500
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SPAN_RE = re.compile(r"`((?:references|scripts|assets)/[^`\s]+)`")


def frontmatter(text):
    """Return a dict of key: value pairs from the frontmatter, or None."""
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    if not m:
        return None
    return dict(re.findall(r"^([\w-]+):[ \t]*(.*)$", m.group(1), re.M))


def linked_paths(text):
    """Return relative file paths that SKILL.md links to, outside fenced blocks."""
    body = re.sub(r"```.*?```", "", text, flags=re.S)
    found = []
    for target in LINK_RE.findall(body):
        target = target.split("#")[0]
        if target and not re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
            found.append(target)
    found.extend(SPAN_RE.findall(body))
    return list(dict.fromkeys(found))


def lint_skill(folder):
    """Return a list of (kind, detail) findings for one skill folder."""
    skill = folder / "SKILL.md"
    if not skill.is_file():
        return [("MISSING_SKILL_MD", "no SKILL.md in this folder")]
    text = skill.read_text(encoding="utf-8")
    out = []
    fm = frontmatter(text)
    if fm is None:
        out.append(("NO_FRONTMATTER", "SKILL.md has no frontmatter block"))
        fm = {}
    else:
        name = fm.get("name", "")
        if not NAME_RE.match(name):
            out.append(("BAD_NAME", f"name {name!r} must be lowercase letters, digits and hyphens"))
        elif name != folder.name:
            out.append(("NAME_MISMATCH", f"name {name!r} differs from folder {folder.name!r}"))
        desc = fm.get("description", "").strip()
        if not desc:
            out.append(("EMPTY_DESCRIPTION", "description is missing or empty"))
        elif len(desc) > MAX_DESC:
            out.append(("LONG_DESCRIPTION", f"description has {len(desc)} characters, limit {MAX_DESC}"))
    n = len(text.splitlines())
    if n > MAX_LINES:
        out.append(("LONG_SKILL_MD", f"SKILL.md has {n} lines, limit {MAX_LINES}"))
    for rel in linked_paths(text):
        if not (folder / rel).exists():
            out.append(("BROKEN_LINK", f"{rel} is linked but does not exist"))
    return out


def lint(skills_dir):
    """Return a list of (folder name, kind, detail) for every finding."""
    findings = []
    for folder in sorted(p for p in Path(skills_dir).iterdir() if p.is_dir()):
        findings.extend((folder.name, k, d) for k, d in lint_skill(folder))
    return findings


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    default = Path(__file__).resolve().parent.parent / "skills"
    if len(argv) > 1:
        print("usage: skill_lint.py [SKILLS_DIR]", file=sys.stderr)
        return 2
    skills_dir = Path(argv[0]) if argv else default
    if not skills_dir.is_dir():
        print(f"skill_lint: not a folder: {skills_dir}", file=sys.stderr)
        return 2
    folders = [p for p in skills_dir.iterdir() if p.is_dir()]
    if not folders:
        print(f"skill_lint: no skill folders in {skills_dir}", file=sys.stderr)
        return 2
    findings = lint(skills_dir)
    for name, kind, detail in findings:
        print(f"  [ERROR] {kind:<18} {name}: {detail}")
    print(f"{len(folders)} skill(s) checked, {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
