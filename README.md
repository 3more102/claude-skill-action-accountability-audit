# Action Accountability Audit — Claude Code skill

An original offline checker for a normalized action register: one accountable owner, declared deadline status, and declared closure-reference presence. It does not assess the truth of evidence, contact owners, create reminders or change assignments.

Copy `.claude/skills/action-accountability-audit` into a project's `.claude/skills/` or personal `~/.claude/skills/`, including scripts/references. Invoke `/action-accountability-audit examples/clean.json`. See [official Claude Code skills documentation](https://code.claude.com/docs/en/skills).

Run independently with Python 3.9+ from repository root:

```sh
python3 .claude/skills/action-accountability-audit/scripts/audit.py examples/clean.json
python3 .claude/skills/action-accountability-audit/scripts/audit.py examples/conflicts.json
python3 -m unittest discover -s tests -v
```

0 = no findings/pending review in nonempty register, 1 = findings, 2 = malformed input, 3 = pending review or empty register. See [manifest schema](.claude/skills/action-accountability-audit/references/manifest.md). Date comparison uses only the provided as_of date. Owner/action labels and closure references must be anonymized; findings identify numeric record positions only. Native subprocess tests use synthetic fixtures, not live Claude Code activation.
