---
name: design-patterns
description: Keeps the fleet monitor's use of design patterns in line with Chapter 6 (Design Patterns) of softengbook.org. Use when wrapping an outside library or service, adding a subscriber or listener, choosing between real services and stand-ins, adding behaviour around sending, or when tempted to add a pattern.
---

# Design Patterns (Chapter 6)

Source: Marco Tulio Valente, *Software Engineering: A Modern Approach*, [Chapter 6](https://softengbook.org/chapter6.html). Rules below are paraphrased; section numbers point to the book. Where a rule goes beyond the book, it says so.

## Rules

1. **Wrap every outside service in an adapter.** Kuksa, Zenoh and Pub/Sub each sit behind our own `Protocol` (`Twin`, `Zenoh`, `PubSub`). The adapter (`KuksaTwin`, `RealZenoh`, `RealPubSub`) turns our calls into the library's calls and the library's errors into ours (`TwinUnavailable`, `TransportUnavailable`). The rest of the code never imports the library (6.5).
2. **A subject keeps notifying when one observer fails.** The book's main reason for Observer is that subjects and observers don't depend on each other (6.9). *Our addition, which the book doesn't cover:* for that to hold at run time, the loop that calls observers catches an observer's exception, logs it and goes on, as `KuksaTwin` already does. This applies to every subject: the real adapters, the stand-ins (they must behave like the real service) and `CloudService`'s listeners.
3. **One factory makes the adapters for a run.** Real and stand-in adapters are two families: Kuksa, Zenoh and Pub/Sub that belong together. `build_demo` receives a factory for the family instead of choosing inside private functions. A test that needs a different adapter (for example a lagging twin) passes its own factory. Tests never replace a private function with `monkeypatch` (6.2, Abstract Factory).
4. **Add behaviour around sending by wrapping, not by editing.** Buffering and retry live in `Outbox`, which wraps any send function (`Zenoh.put`, `PubSub.publish`). New behaviour of that kind (logging, metrics) wraps the same way and leaves the adapters alone (6.7).
5. **One instance means one instance created at start-up and passed in.** The clock, storage and config are made once in the wiring and handed to whoever needs them. No module-level instances and no `get_instance()` (6.3: Singleton hides global state and makes tests depend on it).
6. **Add a pattern only for variants that exist.** Before adding a Factory, Strategy or any other pattern, name at least two real variants that exist today or are in the spec. Otherwise write the plain code (6.13: patterns cost extra classes; overusing them is a known problem).

## Where to apply

| # | Change | Files | Rule |
|---|---|---|---|
| 1 | The drain loops call the handler without a `try`. One exception ends the subscription silently: in a run with `RealZenoh`, messages 2 and 3 after a failing message never arrived. Catch, log and continue, as `KuksaTwin.subscribe` does. Same in the stand-ins and in `CloudService._emit`. | `src/fleet/transport/zenoh_real.py`, `pubsub_real.py`, `zenoh.py`, `pubsub.py`, `src/fleet/vehicle/twin.py`, `src/fleet/cloud/service.py` | 2 |
| 2 | Replace `_twin`, `_zenoh`, `_pubsub` and the three `real_*` flags with an adapter factory passed to `build_demo` (`StandInAdapters`, `RealAdapters`). The demo's command line builds one from its flags. The R4 race test passes a factory with its `LaggingTwin` instead of patching `wiring._twin`. | `src/fleet/demo/wiring.py`, `src/fleet/demo/__main__.py`, `tests/integration/test_injection_race.py`, `tests/e2e/test_latency.py` | 3 |

Both rows change `src/` and `tests/`: Phase 2 only.

## Checks

```bash
python swe-book-skills/03-design-patterns/check_patterns.py
```

The script flags a loop that calls an observer (`handler`, `on_change`, `listener`, `callback`) outside a `try` that catches `Exception` (rule 2), and a test that patches a private name (`monkeypatch.setattr(module, "_name", ...)`) (rule 3). Today: 6 observer loops and 1 patched private factory.

## Left alone on purpose

- **Patterns already used well:** adapters for Kuksa, Zenoh and Pub/Sub (6.5); Observer for twin updates, broker messages and dashboard events (6.9); `Outbox` as a wrapper around sending (6.7); `build_demo` as one entry point to the whole system (6.6, Facade); no singletons (6.3).
- **No Strategy for hazard rules.** The spec fixes five hazard types, so `rules.evaluate` stays one plain function (6.8, 6.13).
- **No Strategy for retry.** `Outbox` and `connect_with_retry` both back off from 0.5 s to 8 s, but there is only one policy. A shared helper is enough; a pattern would be patternitis (6.13).
- **No Builder.** Python keyword arguments and dataclasses (`DemoOptions`) already give optional settings with defaults (6.12).
- **`close()` missing from the adapter protocols.** `Demo.stop` checks `getattr(adapter, "close", None)`. This is an interface question for Design Principles (Chapter 5), not a pattern.
- **`pipeline/transforms.read_pubsub`** calls the Pub/Sub library directly, outside the adapter (R7 sits there). It belongs to the DevOps plan (`specs/v2-devops-plan.md`), so it is left to that work.
