# Contributing

Start from the [project state](docs/PROJECT_STATE.md) and the [active roadmap](docs/ROADMAP.md). Use a short branch from current `main`, include the planning ID in the branch and PR, and use Conventional Commits in English. Keep at most two active code-change PRs during normal work and record dependencies when stacking is necessary.

```text
docs/RIFT-002-competitor-audit
docs(research): document competitor evidence
```

Run the local checks before review and record the commands and results in the PR.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m pytest
```

Keep mainline changes in a PR. The owner reviews changes to public contracts, experimental results, licensing, or time semantics before merge. Record hosted CI status separately from local checks. Add an issue's acceptance evidence before closing it. Keep historical experiment inputs and outputs intact so their manifests remain verifiable. Retain negative findings and unsuccessful runs in the [research log](docs/RESEARCH_LOG.md).

Test new accounting behavior against exact expectations. Use small, valid generated traces where a useful property applies, with fixed Hypothesis settings and no shared example cache. Keep synthetic mutations distinct from engine-specific issues. For packaging changes, verify the wheel outside the checkout against the [quickstart](examples/README.md).

Keep interventions within offline simulations. Preserve local data and database rules in [AGENTS.md](AGENTS.md) and review the [data policy](docs/research/DATA_LICENSES.md) before sharing inputs or outputs.
