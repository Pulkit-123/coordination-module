# Decisions

One markdown file per decision (`YYYY-MM-DD-slug.md`), created with `coord decide`.

Why one file per decision instead of one shared `CONTEXT.md`?
- Parallel branches never collide or silently duplicate rows under `merge=union`.
- Decisions are reviewed in the same pull request as the code they explain.
- `coord why <topic>` searches both current files and deleted git history.
