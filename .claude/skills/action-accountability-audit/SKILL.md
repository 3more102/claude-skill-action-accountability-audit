---
name: action-accountability-audit
description: Audit a local normalized action-item register for missing or ambiguous accountable owners, overdue actions, missing deadlines and inconsistent closure references as of an explicit assessment date. Use for declared accountability reviews, not real reminders, scheduling or verifying completed work.
---
# Action accountability audit

1. Confirm the declared assessment date, anonymized owner identifiers, stable action IDs, state, due dates and closure-reference declarations. Read [manifest schema](references/manifest.md). Do not infer ownership from participants or task descriptions. Historical owners are not current assignments.
2. Run `python3 <this-skill-directory>/scripts/audit.py <caller-selected-manifest.json>`. It reads one local file; comparison uses the declared date, never the current date. No calendars, contacts, evidence reads or messages.
3. Exit 0 means no detected accountability findings in a nonempty declared register; 1 means findings; 2 malformed/unreadable input; 3 review required (unassessed closure, completed action without due-date evidence or empty register). Distinguish due today (not overdue), open overdue, completed late (historical), canceled (not completed), unassigned/ambiguous and missing or unassessed closure references.
4. Explain actionable gaps using numeric record positions. A present closure reference is only a caller declaration, not proof of work or authorization. Do not claim real ownership, completion, compliance, safety, or permission to contact a person. Do not generate reminders, assign or reassign work, or modify the action register without separate user direction.

Keep the audit scoped to the supplied anonymized manifest.
