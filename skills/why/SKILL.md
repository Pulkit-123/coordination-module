---
name: why
description: Explain why a decision was made, rejected, or superseded by tracing `docs/decisions/` and git history (including deleted lines) using `coord why`. Use whenever someone asks why X was chosen, dropped, or changed.
---

# why

Run:

```bash
coord why "<topic>"
```

Use short keywords (`"postgres"`, `"offline mode"`), not a full sentence.

## How to answer

- State what was decided, when, by whom, and the rejected alternatives if recorded.
- Cite the exact file path (`docs/decisions/...`) or commit SHA returned.
- If a line came from **Deleted lines** in git history, note that it was later removed.
- If nothing was found, say so plainly — never fabricate a plausible-sounding reason.
