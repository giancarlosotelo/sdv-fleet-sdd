---
name: architecture
description: Keeps the fleet monitor's high-level structure in line with Chapter 7 (Architecture) of softengbook.org. Use before adding a package, moving code between packages, adding an import across packages, or changing how vans, cloud, dashboard and pipeline talk to each other.
---

# Architecture (Chapter 7)

Source: Marco Tulio Valente, *Software Engineering: A Modern Approach*, [Chapter 7](https://softengbook.org/chapter7.html). Rules below are paraphrased; section numbers point to the book.

## The architecture we keep

```
vans ──Zenoh──► bridge ──► Pub/Sub topics (telemetry, hazard) ──► cloud service ──► storage
                                                                        │
                                                                    dashboard
pipeline (Beam): message files ──► its own storage
```

## Rules

1. **Vans and cloud talk only through publish/subscribe with topics.** Vans never import cloud code, and the cloud never calls a van directly. This keeps them decoupled in space and time. (7.5, 7.6)
2. **Message formats live only in `contracts/`.** Both sides depend on the contract, not on each other. Change a format there first, on purpose. (7.5)
3. **Cloud side layers: dashboard → service → storage.** A layer uses only the one below it. The dashboard never touches storage. (7.2, 7.2.1)
4. **The browser only draws.** Logic stays on the server (MVC: presentation separate from the model). (7.3)
5. **Each part owns its data.** The pipeline has its own local SQLite file and does not share the cloud service's database or storage code. (7.4.1)
6. **No microservices.** A small team and a 2-second latency target make them all cost and no gain. Keep one codebase with clear packages. (7.4.2)
7. **No big ball of mud.** Dependencies go one way with no loops. Every new import across packages must follow the allowed arrows below. (7.8)

## Allowed arrows

| Package | May import | Must not import |
|---|---|---|
| `contracts` | nothing from `fleet` | `fleet.*` |
| `transport` | `clock`, `contracts` | `vehicle`, `cloud`, `dashboard`, `pipeline`, `demo` |
| `vehicle` | `transport`, `routes`, `config`, `clock`, `contracts` | `cloud`, `dashboard`, `pipeline`, `demo` |
| `cloud` | `transport`, `config`, `clock`, `contracts` | `vehicle`, `dashboard`, `pipeline`, `demo` |
| `dashboard` | `cloud.service`, `config` | `cloud.storage` and other cloud internals, `vehicle`, `pipeline`, `demo` |
| `pipeline` | `contracts`, `config` | `cloud`, `vehicle`, `dashboard`, `demo` |
| `demo` | everything (it wires the parts together) | — |

## Where to apply

- **Change to make:** `src/fleet/pipeline/` imports `fleet.cloud.storage` and writes to the cloud's database. Give the pipeline its own storage module and its own SQLite file (default `out/pipeline.db`), depending only on `contracts/`.
- **Check on every change:** run the script below. It must print `OK`.

```bash
python swe-book-skills/01-architecture/check_deps.py
```

## Left alone on purpose
Pub/sub with topics, the contracts folder, cloud layering, the thin browser, the Beam pipes-and-filters pipeline. These already follow the book.
