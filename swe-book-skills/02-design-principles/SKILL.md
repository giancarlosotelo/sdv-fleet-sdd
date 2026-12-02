---
name: design-principles
description: Keeps the fleet monitor's classes and modules in line with Chapter 5 (Design Principles) of softengbook.org. Use when adding or changing a class, adding methods to an existing class, passing messages between modules, or reaching into another object.
---

# Design Principles (Chapter 5)

Source: Marco Tulio Valente, *Software Engineering: A Modern Approach*, [Chapter 5](https://softengbook.org/chapter5.html). Rules below are paraphrased; section numbers point to the book.

## Rules

1. **One reason to change per class.** A class that handles messages doesn't also build what the dashboard shows. Keep presentation separate from logic. (5.4, 5.6.1)
2. **Hide data formats behind types.** Code outside `contracts/` never reads a message by dictionary key (`msg["vehicle_id"]`). It uses the typed message objects `contracts/` returns, so a format change stays in one place. (5.3, 5.5)
3. **Don't touch another object's private parts.** Never use `other._something`. Ask the object to do it through a public method. (5.3, 5.6.5)
4. **Depend on interfaces.** Real services and stand-ins sit behind a `Protocol` (Twin, Zenoh, PubSub, Storage, Clock). New external services get one too. (5.6.3)
5. **Keep functions simple.** Cyclomatic complexity at most 10 per function. (5.7.4)
6. **No shared global state** between modules. (5.5)
7. **One style for one problem.** Same naming style, one config loader, one way to do a given job. (5.2)

## Where to apply

| # | Change | Files | Rule |
|---|---|---|---|
| 1 | `CloudService` (19 methods) also builds the dashboard's data: vehicle view, latency view, route table, snapshot. Move those into their own class (for example `DashboardViews`). `CloudService` keeps only message handling. | `src/fleet/cloud/service.py`, `src/fleet/dashboard/app.py` | 1 |
| 2 | Messages travel as raw dictionaries. `contracts.validate()` returns typed objects (for example `Telemetry` and `HazardEvent`), and the rest of the code uses their fields. | `contracts/__init__.py`, `src/fleet/cloud/` (alerts, ingest, service, trips), `src/fleet/pipeline/transforms.py` | 2 |
| 3 | The demo stops the cloud service by cancelling its private `_task`. Add `CloudService.stop()` and call it instead. | `src/fleet/cloud/service.py`, `src/fleet/demo/wiring.py` | 3 |

## Checks

Run both. Each must pass.

```bash
ruff check src contracts --select C901 --config "lint.mccabe.max-complexity=10"
python swe-book-skills/02-design-principles/check_design.py
```

`check_design.py` flags classes with more than 12 methods (the book gives no fixed limit; 12 is our line for "look at this class") and any access to another object's private attribute.

## Left alone on purpose
Interfaces for every external service, small focused classes (`AlertBook`, `Ingest`, `OfflineMonitor`, `TripTracker`), simple functions (max complexity today is 9), no globals, consistent naming. These already follow the book.
