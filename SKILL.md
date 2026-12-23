---
name: lean-skill-router
description: Routes specialized tasks to inactive vault skills and disabled plugins on demand. Skip for trivial Q&A, direct reasoning, or simple one-line edits.
---

# Lean Skill Router

Load only the minimum skills and plugins needed for the current task.

## 1. Zero-Skill Fast Path
If the request can be solved cleanly with general reasoning or direct edits, load **zero** vault skills and enable **zero** plugins or MCP servers. Proceed directly.

## 2. Black-Box Script Usage
Run the router via CLI instead of reading its code or index raw into context:
```bash
python3 scripts/vault_router.py --help
```
Use the installed path where this skill lives (e.g., `~/.claude/skills/lean-skill-router/scripts/vault_router.py` or `~/.gemini/config/skills/lean-skill-router/scripts/vault_router.py`). Never read `vault_router.py` or `index.json` raw into context.

## 3. Targeted Skill Selection
For specialized multi-step tasks:
1. Match intent:
   ```bash
   python3 <skill-dir>/scripts/vault_router.py match "<concise task intent>" --top 3
   ```
2. If it returns `[]`, use general reasoning.
3. Otherwise load at most **1–2** genuinely relevant `SKILL.md` files from the returned `path` values. Read only needed sections if a file is large. Ignore all other matches.

## 4. Plugin & MCP Gating
- Do not invoke unrelated plugins or MCP tools.
- If a task strictly requires a disabled plugin or MCP server, run:
  ```bash
  python3 <skill-dir>/scripts/vault_router.py plugins --match "<task>"
  ```
- Ask before enabling a plugin or MCP server, remind the user that a session reload may be required, and provide the exact `disable` command to run afterward.

## 5. Minimal-Token Execution Rules
- Never narrate internal routing or matching steps in the final reply.
- Read files selectively (line ranges or search first); never dump entire folders or large logs into context.
- Keep outputs direct, complete, well-formatted, and free of filler intros or redundant summaries.
- If a vault skill or plugin was actually used, end with one short line: `Used: <names>`. If none were needed, omit it.
