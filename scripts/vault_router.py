#!/usr/bin/env python3
"""Zero-dependency CLI router for an inactive local skill vault.

Works with Claude Code (~/.claude/), Gemini/agent configs (~/.gemini/config/),
or custom directories via environment variables:
  SKILL_VAULT_DIR    - path to vault root (default: auto-detected)
  SKILL_ACTIVE_DIR   - path to active skills dir (default: auto-detected)
  SKILL_PLUGINS_DIR  - path to plugins dir (default: auto-detected)
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent


def _detect_paths() -> tuple[Path, Path, Path]:
    """Auto-detect Claude Code vs ~/.gemini/config vs generic ~/.agents layout."""
    if os.environ.get("SKILL_VAULT_DIR"):
        vault = Path(os.environ["SKILL_VAULT_DIR"]).expanduser()
    elif ".claude" in SKILL_ROOT.parts:
        vault = HOME / ".claude" / "skill-vault"
    elif ".gemini" in SKILL_ROOT.parts:
        vault = HOME / ".gemini" / "skill-vault"
    else:
        vault = HOME / ".claude" / "skill-vault" if (HOME / ".claude").is_dir() else HOME / ".gemini" / "skill-vault"

    if os.environ.get("SKILL_ACTIVE_DIR"):
        active = Path(os.environ["SKILL_ACTIVE_DIR"]).expanduser()
    elif ".claude" in SKILL_ROOT.parts:
        active = HOME / ".claude" / "skills"
    elif ".gemini" in SKILL_ROOT.parts:
        active = HOME / ".gemini" / "config" / "skills"
    else:
        active = SKILL_ROOT.parent

    if os.environ.get("SKILL_PLUGINS_DIR"):
        plugins = Path(os.environ["SKILL_PLUGINS_DIR"]).expanduser()
    elif ".claude" in SKILL_ROOT.parts:
        plugins = HOME / ".claude" / "plugins"
    else:
        plugins = HOME / ".gemini" / "config" / "plugins"

    return vault, active, plugins


VAULT_DIR, ACTIVE_SKILLS_DIR, PLUGINS_DIR = _detect_paths()
VAULT_SKILLS_DIR = VAULT_DIR / "skills"
INDEX_PATH = VAULT_DIR / "index.json"
BACKUP_PATH = VAULT_DIR / "migration-backup.json"

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for",
    "from", "how", "i", "in", "is", "it", "me", "my", "no", "not", "of",
    "on", "or", "our", "so", "that", "the", "this", "to", "use", "used",
    "using", "want", "when", "with", "you", "your", "should", "need",
}


def parse_frontmatter(skill_md: Path) -> dict:
    """Read only YAML frontmatter name and description from a SKILL.md."""
    try:
        with skill_md.open("r", encoding="utf-8", errors="replace") as f:
            lines = []
            for i, line in enumerate(f):
                if i > 60:
                    break
                lines.append(line)
    except OSError:
        return {}

    if not lines or lines[0].strip() != "---":
        return {}

    fm_lines = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        fm_lines.append(line.rstrip("\n"))

    data = {}
    current_key = None
    buf = []
    for line in fm_lines:
        m = re.match(r"^([a-zA-Z0-9_-]+):\s*(.*)$", line)
        if m and not line.startswith((" ", "\t")):
            if current_key:
                data[current_key] = " ".join(buf).strip()
            current_key = m.group(1).lower()
            val = m.group(2).strip()
            if val in (">-", ">", "|", "|-", ""):
                buf = []
            else:
                buf = [val.strip("\"'")]
        elif current_key:
            buf.append(line.strip())
    if current_key:
        data[current_key] = " ".join(buf).strip()
    return data


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9][a-z0-9_-]*", text.lower())
    return [w for w in words if len(w) > 1 and w not in STOPWORDS]


def trim_summary(desc: str, max_words: int = 12) -> str:
    cleaned = re.sub(r"\s+", " ", desc).strip()
    words = cleaned.split(" ")
    if len(words) <= max_words:
        return cleaned
    return " ".join(words[:max_words]).rstrip(".,;:") + "..."


def cmd_index(_args: argparse.Namespace) -> int:
    VAULT_SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    entries = []
    for skill_md in sorted(VAULT_SKILLS_DIR.glob("*/SKILL.md")):
        fm = parse_frontmatter(skill_md)
        name = fm.get("name") or skill_md.parent.name
        desc = fm.get("description", "")
        raw_tags = tokenize(f"{name.replace('-', ' ')} {desc}")
        tags = list(dict.fromkeys(raw_tags))[:16]
        entries.append({
            "id": skill_md.parent.name,
            "name": name,
            "path": str(skill_md),
            "tags": tags,
            "summary": trim_summary(desc, 12),
        })

    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    print(f"Indexed {len(entries)} skills -> {INDEX_PATH}")
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    if not INDEX_PATH.exists():
        print("[]")
        return 0
    try:
        entries = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print("[]")
        return 0

    q_tokens = set(tokenize(args.query))
    if not q_tokens:
        print("[]")
        return 0

    scored = []
    for item in entries:
        tags = set(item.get("tags", []))
        name_tokens = set(tokenize(item.get("name", "").replace("-", " ")))
        summary_tokens = set(tokenize(item.get("summary", "")))
        overlap = len(q_tokens & tags) + len(q_tokens & name_tokens) * 2 + len(q_tokens & summary_tokens)
        if overlap >= 2 or (len(q_tokens) == 1 and overlap >= 1 and (q_tokens & name_tokens)):
            scored.append((overlap, {
                "name": item["name"],
                "score": overlap,
                "summary": item["summary"],
                "path": item["path"],
            }))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    results = [pair[1] for pair in scored[: args.top]]
    print(json.dumps(results, separators=(",", ":")))
    return 0


def _run_cmd(cmd: list[str]) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            return res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _collect_plugins() -> list[dict]:
    items = []
    for cli in (["claude", "mcp", "list"], ["agy", "plugin", "list"], ["agy", "mcp", "list"]):
        out = _run_cmd(cli)
        if not out:
            continue
        kind = "mcp" if "mcp" in cli else "plugin"
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            status = "disabled" if "disabled" in line.lower() else "enabled"
            name = line.split()[0]
            items.append({"kind": kind, "name": name, "status": status, "info": line})

    if not items and PLUGINS_DIR.is_dir():
        for p in sorted(PLUGINS_DIR.iterdir()):
            if not p.is_dir():
                continue
            count = sum(1 for _ in p.rglob("SKILL.md"))
            items.append({
                "kind": "plugin",
                "name": p.name,
                "status": "installed",
                "info": f"{p.name} ({count} skills)",
            })
    return items


def cmd_plugins(args: argparse.Namespace) -> int:
    items = _collect_plugins()
    if args.match:
        q_tokens = set(tokenize(args.match))
        items = [
            it for it in items
            if q_tokens & set(tokenize(f"{it['name'].replace('-', ' ')} {it['info']}"))
        ]

    if not items:
        print("[]")
        return 0
    for it in items:
        print(f"{it['kind']}:{it['name']} [{it['status']}] {it['info']}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    if not BACKUP_PATH.exists():
        print(f"No backup manifest found at {BACKUP_PATH}", file=sys.stderr)
        return 1
    try:
        manifest = json.loads(BACKUP_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Failed to read manifest: {exc}", file=sys.stderr)
        return 1

    if not isinstance(manifest, dict) or not manifest:
        print("Backup manifest is empty; nothing to restore.")
        return 0

    target = args.name
    keys = list(manifest.keys()) if target == "all" else [target]
    restored = 0
    for name in keys:
        if name not in manifest:
            print(f"Not found in manifest: {name}", file=sys.stderr)
            continue
        rec = manifest[name]
        src = Path(rec["vault_path"])
        dst = Path(rec["original_path"])
        if not src.exists():
            print(f"Vault path missing for {name}: {src}", file=sys.stderr)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        del manifest[name]
        restored += 1
        print(f"Restored {name} -> {dst}")

    BACKUP_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Total restored: {restored}")
    return 0


def cmd_stats(_args: argparse.Namespace) -> int:
    active_count = len(list(ACTIVE_SKILLS_DIR.glob("*/SKILL.md"))) if ACTIVE_SKILLS_DIR.is_dir() else 0
    vault_count = len(list(VAULT_SKILLS_DIR.glob("*/SKILL.md"))) if VAULT_SKILLS_DIR.is_dir() else 0
    plugin_skill_count = sum(1 for _ in PLUGINS_DIR.rglob("SKILL.md")) if PLUGINS_DIR.is_dir() else 0
    index_bytes = INDEX_PATH.stat().st_size if INDEX_PATH.exists() else 0

    active_chars = 0
    if ACTIVE_SKILLS_DIR.is_dir():
        for sm in ACTIVE_SKILLS_DIR.glob("*/SKILL.md"):
            fm = parse_frontmatter(sm)
            active_chars += len(fm.get("name", "")) + len(fm.get("description", ""))
    est_active_tokens = max(1, active_chars // 4) if active_chars else 0

    print(f"Active skills: {active_count} (~{est_active_tokens} startup tokens) [{ACTIVE_SKILLS_DIR}]")
    print(f"Vault skills: {vault_count} (0 startup tokens) [{VAULT_SKILLS_DIR}]")
    print(f"Plugin skills: {plugin_skill_count} [{PLUGINS_DIR}]")
    print(f"Index size: {index_bytes} bytes ({INDEX_PATH})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Zero-dependency router for an inactive local skill vault"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_index = sub.add_parser("index", help="Build compact index.json from vault skills")
    p_index.set_defaults(func=cmd_index)

    p_match = sub.add_parser("match", help="Match a task query against index.json")
    p_match.add_argument("query", help="Concise task intent")
    p_match.add_argument("--top", type=int, default=3, help="Max results (default 3)")
    p_match.set_defaults(func=cmd_match)

    p_plugins = sub.add_parser("plugins", help="List installed plugins and MCP servers")
    p_plugins.add_argument("--match", default="", help="Filter by task keywords")
    p_plugins.set_defaults(func=cmd_plugins)

    p_restore = sub.add_parser("restore", help="Restore skill(s) from migration-backup.json")
    p_restore.add_argument("name", help="Skill name or 'all'")
    p_restore.set_defaults(func=cmd_restore)

    p_stats = sub.add_parser("stats", help="Show active/vault counts and token estimate")
    p_stats.set_defaults(func=cmd_stats)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
