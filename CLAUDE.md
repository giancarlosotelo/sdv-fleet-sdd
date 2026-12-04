# SDV Fleet Monitor (V2: book skills)

SDV Fleet Operations & Hazard Monitor. V2 improves the V1 code by applying skills built from Marco Tulio Valente's *Software Engineering: A Modern Approach* ([softengbook.org](https://softengbook.org)).

- **What the product does:** `docs/product-brief.md`. The existing tests are the behavior baseline.
- **How it is built:** only the skills in `.claude/skills/`. V1's skills and workflow are retired (tag `v1-final`).

## Workflow

Apply the skills' "Where to apply" changes in this order. One change at a time, each on its own short branch.

| # | Skill | Change |
|---|---|---|
| 1 | `testing` | Add `wait_until` to `tests/harness/` and replace the hand-written wait loops |
| 2 | `testing` | Replace fixed waits with `wait_until` or the fake clock |
| 3 | `testing` | Fix the flaky test; the 20-run check must show no failures |
| 4 | `architecture` | The pipeline gets its own storage and stops importing `fleet.cloud` |
| 5 | `design-principles` | `CloudService.stop()` instead of the demo touching `_task` |
| 6 | `design-principles` | Move the dashboard views out of `CloudService` |
| 7 | `design-principles` | Typed messages from `contracts/` instead of raw dictionaries |
| 8 | `design-patterns` | Catch, log and continue in the observer loops |
| 9 | `design-patterns` | Adapter factory for the demo; tests stop patching private names |
| 10 | `testing` | Coverage tests for the real-service adapters (needs `pytest-cov`: ask the team first) |

Steps 1–3 come first because every later step is a refactor and needs reliable tests to prove nothing changed. `devops-delivery` is already applied; use it only for CI/CD changes.

For each change:

1. Load the step's skill and read its "Where to apply" row.
2. Run its check and note the result (the "before").
3. Make the change. Behavior stays the same: if a test has to change, say why.
4. Run every skill's check and all tests (commands below). The step's problem is gone, and no check shows a new one.
5. Show the output before saying the step is done.
6. Commit only that change, then branch → PR → merge. Every merge to `master` deploys, so never push to `master` directly.

## Commands

```bash
python .claude/skills/architecture/check_deps.py
python .claude/skills/design-principles/check_design.py
ruff check src contracts --select C901 --config "lint.mccabe.max-complexity=10"
python .claude/skills/design-patterns/check_patterns.py
python .claude/skills/testing/check_tests.py                 # add --repeat 20 for step 3 (~20 min)

.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -m "not real" --ignore=tests/pipeline
.venv-pipeline/bin/pytest tests/pipeline
```

On Windows, use `.venv\Scripts\` instead of `.venv/bin/`. Tests marked `real` need Docker (`deploy/compose.yaml`); CI runs them.

## Rules

- Keep explanations short and high level.
- No change that needs cloud or database access we don't have. If one does, add a local fallback (for example a local SQLite file).
- Don't touch the DevOps files (`Jenkinsfile`, `deploy/`, `specs/v2-devops-plan.md`) outside a `devops-delivery` change.
- The before/after slides for the report are in `report/book-skills-before-after.pptx` (one or more slides per skill). If a change ends up different from its slide, say so.

## Where things go

| What | Where |
|---|---|
| Skills and their check scripts | `.claude/skills/<skill>/` |
| Report material (before/after slides) | `report/` |
| Specs and plans | `specs/` |
| Development measurements (time, tokens, defects, rework), one row per step | `measurements/dev-log.csv` |

## Stack

- Python 3.12, pytest.
- Vehicle side: Eclipse Kuksa (VSS signals), Eclipse Zenoh, Eclipse Ankaios.
- Cloud data platform: Google Pub/Sub → Dataflow (Apache Beam) → storage.
