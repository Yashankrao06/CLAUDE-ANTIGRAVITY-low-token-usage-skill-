# lean-skill-router

A token-efficient **Vault + On-Demand Router** skill for AI coding agents (works with **Claude Code** and other `SKILL.md`-compatible tools). Keep only this tiny router skill active (~40 startup tokens) and store everything else in an inactive vault so unused skills stop draining your context budget.

## Structure

```text
lean-skill-router/
├── SKILL.md                  # Compact router instructions
└── scripts/
    └── vault_router.py       # Zero-dependency Python 3 CLI (stdlib only)
```

## Install

### Claude Code
```bash
mkdir -p ~/.claude/skills ~/.claude/skill-vault/skills
cp -r . ~/.claude/skills/lean-skill-router
chmod +x ~/.claude/skills/lean-skill-router/scripts/vault_router.py
```

### Other `SKILL.md` Agents
```bash
mkdir -p ~/.gemini/config/skills ~/.gemini/skill-vault/skills
cp -r . ~/.gemini/config/skills/lean-skill-router
chmod +x ~/.gemini/config/skills/lean-skill-router/scripts/vault_router.py
```

Custom paths can also be set via environment variables: `SKILL_VAULT_DIR`, `SKILL_ACTIVE_DIR`, and `SKILL_PLUGINS_DIR`.

## Usage

```bash
ROUTER=~/.claude/skills/lean-skill-router/scripts/vault_router.py

# Build compact index.json from skills in your vault
python3 "$ROUTER" index

# Match a task query (returns top <= 3 compact JSON matches, or [])
python3 "$ROUTER" match "review pull request for security" --top 3

# List installed plugins / MCP servers (or filter with --match)
python3 "$ROUTER" plugins --match "github"

# Show active/vault counts and estimated startup tokens
python3 "$ROUTER" stats

# Roll back skill(s) using migration-backup.json
python3 "$ROUTER" restore <skill-name|all>
```

You can also invoke it manually with `/lean-skill-router`.

## License

MIT
