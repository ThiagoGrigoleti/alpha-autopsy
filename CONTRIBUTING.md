# Contributing

Start from the [project state](docs/PROJECT_STATE.md) and the [Phase 0 backlog](docs/PHASE_0.md). Work on one issue at a time. Use a short branch from current `main`, include the planning ID in the branch and PR, and use Conventional Commits in English.

```text
docs/RIFT-002-competitor-audit
docs(research): document competitor evidence
```

Run the local checks before review and record the commands and results in the PR.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

Keep mainline changes in a PR. The owner reviews changes to public contracts, experimental results, licensing, or time semantics before merge. Record a hosted CI failure separately from local checks. Add an issue's acceptance evidence before closing it. Retain negative findings and unsuccessful runs in the [research log](docs/RESEARCH_LOG.md).

Keep interventions within offline simulations. Preserve local data and database rules in [AGENTS.md](AGENTS.md) and review the [data policy](docs/research/DATA_LICENSES.md) before sharing inputs or outputs.
