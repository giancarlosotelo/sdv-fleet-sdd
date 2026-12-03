---
name: testing
description: Keeps the fleet monitor's tests in line with Chapter 8 (Testing) of softengbook.org. Use when writing or changing a test, when a test fails only sometimes, before calling a change done, or when touching code that talks to Kuksa, Zenoh or Pub/Sub.
---

# Testing (Chapter 8)

Source: Marco Tulio Valente, *Software Engineering: A Modern Approach*, [Chapter 8](https://softengbook.org/chapter8.html). Rules below are paraphrased; section numbers point to the book. Where a rule goes beyond the book, it says so.

## Rules

1. **Don't wait a fixed time for a result.** A test that sleeps and then checks passes on a fast machine and fails on a busy one: the book's example of a flaky test (8.3.1). First choice, from the book: test the logic without real time, through the injected `Clock` and stand-ins, as the unit tests already do (8.5.2). When a test has to cross a real async boundary (twin, broker, websocket), wait for the condition itself with a timeout. *This second part is ours, not the book's: the book only offers the first.* One fixed wait stays allowed: a short quiet period right after a condition wait, to show that nothing extra arrives.
2. **One shared way to wait.** Condition waits go through one `wait_until(check, timeout_s)` in `tests/harness/`. No hand-written `for _ in range(...): sleep` loops in test files: today there are eight, each with its own step and timeout (8.3.2, code duplication).
3. **Prove a test is repeatable before calling it done.** Any test that touches the twin, a broker, the demo or timing runs 20 times under CPU load (CI-like) before the change counts as done. Report each test that failed at least once with its failure rate. One failure in 20 means flaky: find the cause. Don't add retries or rerun until green (8.3.1). *The 20-run procedure comes from our DevOps findings (`specs/v2-devops-plan.md`, R4), not from the book.* Two habits from the same findings: assert on one consistent snapshot, not on values read at different moments, and real Pub/Sub subscriptions in tests are named and durable, so a restart doesn't drop messages (R2).
4. **Keep the pyramid.** Most tests are unit tests, fewer are integration tests, fewest are end-to-end (8.1: about 70/20/10). New behaviour gets a unit test first. Add an integration test only for a real boundary, an end-to-end test only for a whole flow.
5. **Unit tests never touch the network or a real service.** They use stand-ins behind the same `Protocol` as the real service, and the network guard (`tests/harness/network.py`) stays on (8.6). Tests of a real adapter (Kuksa, Zenoh, Pub/Sub) run against the real service and are marked `real` (8.8).
6. **Test every threshold at its boundary.** For each hazard rule: just below, at, and just above the threshold (for example coolant 90.00 → nothing, 90.01 → high) (8.10.2).
7. **Every bug gets a test that reproduces it**, written before the fix and failing without it. It stays in the suite and names the REQ or R-item it covers (8.2.2, 8.2.3).
8. **Look at what no test runs.** Before calling a change done, check coverage of the files you changed, statement and branch (8.4, 8.4.2). The book sets no fixed target and says to watch the trend (8.4.1). Our line: the total stays at 85 % or more (Google's figure in 8.4.1; today 89 %). Code that talks to real services stays at 80 % or more, counted with the `real` tests in CI. *This focus on adapters is ours: the bugs found in the cloud (R2, R7) sat in lines no local test runs.*

## Where to apply

| # | Change | Files | Rule |
|---|---|---|---|
| 1 | Replace fixed waits for a result with `wait_until`, or with the fake clock where the code under test takes one. | `tests/e2e/test_failures.py`, `test_fleet_shape.py`, `test_latency.py`, `tests/integration/test_demo_startup.py`, `test_injection_race.py`, `test_transport_contract.py` | 1 |
| 2 | Add `wait_until(check, timeout_s)` to `tests/harness/`. Replace the eight hand-written loops, including the local `until` and `eventually` helpers. | `tests/harness/`, `tests/e2e/test_failures.py`, `tests/integration/test_demo_startup.py`, `test_transport_contract.py`, `test_twin_contract.py`, `tests/unit/test_twin_kuksa.py` | 2 |
| 3 | Run the 20-run check. Today: `test_req121_injected_brakes_all_alert_when_the_detector_lags` failed 1 of 20 (5 %). It sleeps 1 s after injecting before it reads the report. | `tests/integration/test_injection_race.py` | 1, 3 |
| 4 | Add adapter tests until each real-service file reaches 80 %. Today, without Docker: `zenoh_real.py` 28 %, `pubsub_real.py` 41 %, `twin_kuksa.py` 71 %. Check again in CI, where the `real` tests run. | `tests/integration/` (marked `real`) | 8 |

Rows 1–3 change only `tests/`. Row 4 needs the `pytest-cov` dependency: ask the team before Phase 2.

## Checks

```bash
python swe-book-skills/04-testing/check_tests.py              # rules 1 and 2, a few seconds
python swe-book-skills/04-testing/check_tests.py --repeat 20  # rule 3, about 20 minutes
python swe-book-skills/04-testing/check_tests.py --coverage   # rule 8, needs pytest-cov
```

With no option, the script reads the test files and flags fixed waits for a result (rule 1) and hand-written wait loops (rule 2). `--repeat N` runs the stand-in integration and end-to-end tests N times with all but one CPU kept busy, and prints each failing test with its failure rate. `--coverage` runs the stand-in tests with branch coverage and flags a total under 85 % and real-service files under 80 %; where `apache_beam` isn't installed it leaves the pipeline out of the total. Each mode exits 1 when it finds a problem.

Today: 13 fixed waits and 8 wait loops; 1 flaky test in 20 runs; total 90 % (89 % with the pipeline tests), with the three real-service files under 80 %.

## Left alone on purpose

The pyramid (187 unit, 32 integration, 9 end-to-end), the network guard and stand-ins, the boundary tests in `tests/unit/test_rules.py`, the R4 bug test in `tests/unit/test_publisher.py`, the fake clock, and REQ traceability in `tests/test_traceability.py`. These already follow the book. Tests with more than one assert stay as they are: each checks one behaviour (8.3.3). Slow tests (5–8 s) stay in the default run: the whole suite takes about a minute.
