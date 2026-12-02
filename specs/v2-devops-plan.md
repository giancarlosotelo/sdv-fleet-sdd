# V2 delivery plan: CI/CD and cloud deployment (REQ-143)

Status: **approved 2026-12-01; files written, setup not run yet.**
Skill: `devops-delivery`. Spec: `specs/fleet-monitor.md` REQ-140 to REQ-143.

## 1. Inputs (decided by the user, 2026-12-01)

- GCP project `project-f2995e59-f5d2-491f-ba8`, region `us-central1` (zone `us-central1-a`).
- I run gcloud, kubectl and helm; I ask once before setup and once before teardown.
- Jenkins on GKE as in the course lab: Helm chart, Kubernetes pod agents, Jenkinsfile from SCM, GitHub webhook.
- Continuous deployment from `master` (the repository's default branch; the skill says `main`).
- Static IPs for the dashboard and for Jenkins.
- Beam pipeline runs as a GKE job until the developers add Dataflow.
- One week on minimal resources, budget about CA$95, then teardown.
- GitHub Actions CI on pull requests (`.github/workflows/ci.yml`) stays as it is.

## 2. Target architecture

```text
GitHub push to master ──webhook──▶ Jenkins controller (GKE, Helm, static IP #1)
  └─ pod agent: lint ▶ unit+standin ▶ pipeline tests ▶ real-service tests (sidecars)
       ▶ Cloud Build: 3 images tagged <SHA> ▶ Artifact Registry
       ▶ deploy cloud (kubectl apply, rollout status) ▶ deploy vans (IAP ssh to VM, Ankaios)
       ▶ smoke test on http://<dashboard IP> ──fail──▶ roll back cloud + vans to previous SHA, build fails
       ▶ record deploy (SHA, build, time)

VM fleet-vans (e2-small)                    GKE cluster fleet (1 Spot e2-standard-4 node)
  ank-server + 3 ank-agents (veh-01..03)      ns jenkins: Jenkins controller (PVC 8Gi)
  per van: databroker, simulator,             ns fleet:
           detector, publisher (podman)         Deployment fleet-cloud (1 replica, PVC 1Gi)
  publisher ──Zenoh tcp──▶ internal LB ───────▶   app: fleet-demo --no-vans --real-zenoh --real-pubsub
                          (static internal IP)    sidecar: zenoh router :7447
                                                  Service LB :80 → app (static IP #2)
                                                CronJob fleet-pipeline every 10 min (PVC 1Gi)
                                                  drains Pub/Sub subscriptions → SQLite
                        Pub/Sub topics telemetry, hazards (real, FLEET_PUBSUB_PROJECT)
```

Images (Artifact Registry repo `fleet`, tag = git SHA, never `:latest`):

| Image | Dockerfile | Entry |
|---|---|---|
| `vehicle` | `deploy/Dockerfile` (exists) | `python -m fleet.vehicle` |
| `cloud` | `deploy/cloud.Dockerfile` (new) | `fleet-demo --no-vans --real-zenoh --real-pubsub --host 0.0.0.0` |
| `pipeline` | `deploy/pipeline.Dockerfile` (new, `.[pipeline]` only: protobuf < 7) | `python -m fleet.pipeline --subscription …` |

Base images pinned by digest. Route geometry is fetched from OSRM once per build in the agent and copied into
the `cloud` and `vehicle` images (`.cache/routes`), so a pod start does not depend on OSRM and every pod of one SHA
runs the same routes. Nothing is committed to git, so this keeps the "fetch, don't commit" decision.

## 3. Code changes

### 3.1 Enablement changes I make (skill scope: default unchanged, few lines, TDD), after approval

Each one is added to REQ-143 as an AC first, then a failing test, then code.

| Proposed AC | File | Why | Default kept |
|---|---|---|---|
| REQ-143 AC3: `fleet-demo --host H` binds the dashboard to `H` | `src/fleet/demo/__main__.py:16`, `src/fleet/demo/wiring.py:30,155` | uvicorn binds `127.0.0.1` hard-coded; a Kubernetes Service and the LB can't reach it | `127.0.0.1` |
| REQ-143 AC4: `fleet.deploy.manifests --image I --zenoh E` set the vehicle image and Zenoh endpoint | `src/fleet/deploy/manifests.py:13,15,61` | Manifests hard-code `fleet-vehicle:0.1.0` and `tcp/127.0.0.1:7447`; on the VM the image is `…/vehicle:<SHA>` and the router is the internal LB | current constants; `deploy/ankaios/*.yaml` regenerate identical |

If you reject either: AC3 fallback is a socat sidecar forwarding `0.0.0.0:8080 → 127.0.0.1:8000` in the pod;
AC4 fallback is `podman tag` of the SHA image to `fleet-vehicle:0.1.0` plus a Zenoh router on the VM bridged to the
GKE router. Both work but add moving parts.

### 3.2 Requests for the developers (outside this skill)

| # | File | Reason | Requirement | What ships now |
|---|---|---|---|---|
| R1 | `src/fleet/pipeline/__main__.py:31`, `transforms.py:37` | Runner is hard-coded `FnApiRunner`, sink is SQLite, source is a batch drain (`read_pubsub` returns when the subscription is empty). Dataflow needs a runner option, a streaming Pub/Sub source and a non-local sink (BigQuery) | REQ-143 "pipeline runs on Pub/Sub + Dataflow" | GKE CronJob every 10 min draining subscriptions `pipeline-telemetry` and `pipeline-hazards` into SQLite on a PVC |
| R2 | `src/fleet/transport/pubsub_real.py:57-60` | `subscribe` creates a new random subscription on every process start and never deletes it: each deploy or restart leaks one per topic, and messages published while the pod is down are lost to the new subscription | REQ-074 (no data loss), REQ-143 | Works; leaked subscriptions are deleted by teardown. Cost is ~0 (no one pulls them) |

REQ-143 status after this plan: vans on VM under Ankaios ✅, cloud service and dashboard on GKE ✅,
real Pub/Sub ✅, pipeline on Dataflow ❌ (R1, GKE CronJob meanwhile), master auto-deploys ✅.

## 4. Delivery Gate

| # | Decision | Evidence | Status |
|---|---|---|---|
| D1 Branching and trigger | Trunk-based on `master`, branches live ≤ 1 day, PR CI (`ci.yml`) unchanged. Jenkins single-branch pipeline job on `master`, created by JCasC/Job DSL in Helm values (no clicking). Trigger `githubPush()`; `pollSCM('H/15 * * * *')` as fallback for webhooks missed while a Spot node restarts. Webhook added by hand in GitHub (setup prints the payload URL; decided 2026-12-01) | `gh repo view`: default branch `master`, repo public (checkout needs no credential) | PASS |
| D2 Stages, fail fast | `lint` (ruff check + format) ▶ `unit+standin` ▶ `pipeline tests` (pipeline venv) ▶ `real-service tests` (3 databrokers on ports 55561-55563, Zenoh, Pub/Sub emulator as agent-pod sidecars, `FLEET_REQUIRE_REAL=1`) ▶ `build+push` (Cloud Build, 3 images in parallel) ▶ `deploy cloud` ▶ `deploy vans` ▶ `smoke` ▶ `record`. Agent test container: `mcr.microsoft.com/playwright/python:v1.65.1-noble` (Python 3.12 + Chromium for the dashboard smoke test), pinned by digest | Measured locally 2026-12-01: lint 0.07 s, unit+standin 46 s (226 passed), pipeline 1.7 s (4 passed). Not yet measured: real tests (Docker daemon down), pip installs (~3 min est.), Cloud Build (~3 min est.). Measured, Jenkins build 8 (merge c666a92, 2026-12-02): webhook to build start 9 s; tests green ~10 min, deployable images ~12-13 min, push to live (smoke PASS) 14 min 27 s, build 14 min 17 s. Over the 10 min target: both venvs are installed in two separate test pods; a pip cache volume is the likely fix (not done) | FAIL on the 10 min target; pipeline works |
| D3 One immutable artifact | Each image built once per commit in Cloud Build, tagged `<git SHA>`, deployed by digest-resolved tag; no `:latest`. Base images and the playwright agent image pinned by digest; Python deps already pinned in `pyproject.toml`; Helm chart, Jenkins plugins, Ankaios and Zenoh router versions pinned in `deploy/` | `pyproject.toml` pins every dependency; `deploy/Dockerfile` base `python:3.12-slim` is not pinned yet → pinned by digest in this work | PASS |
| D4 Deployment mode | Continuous deployment, no human gate. Cloud: `kubectl apply` + `rollout status`; strategy RollingUpdate `maxSurge: 0, maxUnavailable: 1` (single replica on a RWO PVC holding `out/fleet.db`; ~10 s gap, vans' outbox buffers 60 s). Vans: IAP ssh to VM, `podman pull` SHA, regenerate manifests (AC4), `ank apply`. Smoke (120 s timeout): `GET /` 200 and `/api/snapshot` shows veh-01..03 with telemetry newer than 30 s. On failure: re-apply the last good SHA's own manifest (`git show <sha>:deploy/k8s/fleet.yaml`) and its vehicle image, then fail the build. The last good SHA is annotation `fleet/live-sha`, written only after the smoke test passes (changed 2026-12-02: build 6 had annotated a crashed deploy as live, and `rollout undo` could land on a failed revision) | `src/fleet/dashboard/app.py:49,53` (`/`, `/api/snapshot`) | PASS (needs AC3, AC4) |
| D5 Release flags | No unfinished feature is on `master`. Deploy-time switches already exist as config: `FLEET_PUBSUB_PROJECT` (AC1), `--no-vans` (AC2). The Dataflow switch-over (R1) will be a deploy change (CronJob → Dataflow job), not a code flag | REQ-143 AC1, AC2 | N/A: nothing hidden to flag |
| D6 Secrets and access | No secret in repo or Jenkinsfile. Jenkins login required (admin password from the Helm-generated Secret; anonymous read off). Jenkins and dashboard LBs over plain HTTP (no domain/TLS), so Jenkins LB has `loadBalancerSourceRanges` = GitHub hook CIDRs (`api.github.com/meta`) + your IP. Workload Identity, no key files: `fleet-deployer` (Jenkins agent: `cloudbuild.builds.editor`, `iap.tunnelResourceAccessor` + `compute.osAdminLogin` on the VM, `iam.serviceAccountUser` on the VM SA, `storage.objectAdmin` on the Cloud Build bucket; in-cluster RBAC Role on ns `fleet` only), `fleet-builder` (Cloud Build: `artifactregistry.writer` on repo `fleet`, `logging.logWriter`), `fleet-cloud` (`pubsub.editor`: the app creates topics and subscriptions at runtime, `pubsub_real.py:37,59`), `fleet-pipeline` (`pubsub.subscriber` on its 2 subscriptions), `fleet-vans` VM SA (`artifactregistry.reader`, `logging.logWriter`). No GitHub token: the repo is public, Jenkins clones anonymously (decided 2026-12-01) | — | PASS |
| D7 Cost and lifetime | Sizes in §5. Budget CA$95 on the billing account with alerts at 30 / 60 / 90 %. Start = setup day, end = start + 7 days (target 2026-12-08). `deploy/teardown.sh` deletes, in order: GitHub webhook (if `gh` can), k8s Services and PVCs (so GKE releases LBs and disks), cluster, VM, 3 addresses, firewall rules, AR repo, Pub/Sub topics + every subscription on them (incl. R2 leaks), service accounts + bindings, Cloud Build bucket, budget; then lists each resource type and fails if anything is left | §5 | PASS |
| D8 Traceability | Jenkins build description = SHA. No GitHub commit status (no token, decided 2026-12-01), so P6 visibility is the Jenkins job page, not the commit in GitHub. Deployment annotations `fleet/live-sha`, `fleet/live-build`, `fleet/live-at` (after the smoke test), `kubernetes.io/change-cause` (per revision); VM `/opt/fleet/DEPLOYED` with the same fields. Runbook `docs/v2-runbook.md`: live URLs, which SHA is live (`kubectl get deploy fleet-cloud -o jsonpath=…`), logs (Cloud Logging for GKE, `journalctl`/`podman logs` on VM), manual rollback, teardown, cost per day | — | PASS |

## 5. Sizes and cost per day

Prices are us-central1 list prices as I know them; Spot prices float. Recheck in the pricing calculator at setup.
FX assumed 1 USD = 1.38 CAD.

| Resource | Size | USD/day |
|---|---|---|
| GKE zonal Standard cluster fee | 1 cluster, covered by the free tier credit (US$74.40/month, one zonal cluster per billing account) | 0.00 |
| GKE node | 1 × e2-standard-4 **Spot**, autoscaling 1-2 (cap), boot 30 GB pd-balanced | 1.08 + 0.10 |
| PVCs | Jenkins 8 Gi, fleet 1 Gi, pipeline 1 Gi (pd-balanced) | 0.03 |
| VM `fleet-vans` | 1 × e2-small on-demand (3 vans = 12 small processes, ~1 GB), 10 GB pd-balanced | 0.40 + 0.03 |
| External IPs | 2 static (Jenkins, dashboard) + 2 ephemeral (node, VM) | 0.48 |
| Forwarding rules | 3 (Jenkins LB, dashboard LB, Zenoh internal LB; first 5 billed as one) | 0.60 |
| Pub/Sub | ~259k msgs/day at 1 KB min ×(1 publish + 2 deliveries) ≈ 0.8 GB/day, inside 10 GiB/month free | 0.00 |
| Artifact Registry | ~6 GB with cleanup policy keeping the last 5 SHAs | 0.03 |
| Cloud Build | ~9 build-min/commit, inside 2,500 min/month free | 0.00 |
| Logging, monitoring, egress | inside free tiers | 0.05 |
| **Total** | | **≈ 2.80 USD ≈ CA$3.90/day → ≈ CA$27/week** |

Pod requests (fit one e2-standard-4, ~3.9 vCPU / ~13 GiB allocatable): Jenkins 500m/1Gi (limit 1/2Gi, heap 1 GB);
build agent ~1.6 vCPU/3.5Gi during a build only; fleet-cloud app 250m/512Mi + router 50m/64Mi;
pipeline CronJob 500m/1Gi for ~1 min every 10 min, `concurrencyPolicy: Forbid`, `activeDeadlineSeconds: 600`.

Worst case: free-tier credit already used by another cluster on the billing account (+2.40/day) and no Spot
capacity (node on-demand, +2.14/day): ≈ 7.34 USD ≈ **CA$10.10/day → CA$71/week**, still under CA$95.

Risks:
- Spot preemption takes Jenkins and the dashboard down for a few minutes; PVCs survive; poll fallback catches missed pushes.
- Dashboard is public with no auth, and `POST /api/alerts/{id}/ack` lets anyone ack alerts. Open question 2.

## 6. Setup prerequisites and order

Prereqs: `gcloud` + `gke-gcloud-auth-plugin`, `kubectl`, `helm`, `gh` (all installed and logged in 2026-12-01).

1. Enable APIs (container, compute, artifactregistry, cloudbuild, pubsub, iap, iam, billingbudgets) → verify: `gcloud services list --enabled`
2. Budget + addresses + AR repo + Pub/Sub topics/subscriptions + SAs/bindings → verify: list commands show each
3. Cluster + node pool (Workload Identity on) → verify: `kubectl get nodes` Ready
4. VM with Ankaios, podman, 3 agents → verify: `ank get workloads` (empty), IAP ssh works
5. Helm install Jenkins (pinned chart, JCasC job) → verify: login at `http://<jenkins IP>`, anonymous gets 403
6. You add the GitHub webhook by hand (payload URL from setup) → verify: webhook "recent deliveries" 200
7. AC3, AC4 via TDD → verify: failing test, then green, full suite green
8. Push to master → verify: Jenkins build green, dashboard shows 3 vans, time from push to live recorded
9. Rollback drill: commit that breaks the smoke test → verify: build red, previous SHA live again
10. Re-run setup script → verify: no changes (idempotent)

Setup and teardown are `deploy/setup.sh` and `deploy/teardown.sh`, idempotent, all sizes as variables at the top.

## 7. Decisions (2026-12-01)

1. AC3 and AC4 approved and done test-first: REQ-143 AC3/AC4 in the spec, 4 new tests, suite 230 passed;
   default manifests regenerate byte-identical to `deploy/ankaios/`.
2. Dashboard LB open to everyone (accepted: anyone can ack alerts). Jenkins keeps login plus the source-range limit.
3. Billing account `01E7D2-7A99EF-0F4C6C` (CAD) has only this project and no cluster, so the GKE free tier covers
   the cluster fee. `silken-network-254921` is on another account, billing disabled, GKE API never enabled.
   The project already has 9 unrelated Pub/Sub topics from earlier labs; teardown touches only `telemetry`/`hazards`.

## 8. Found while writing the files

- **Ankaios pinned to v0.7.0**, not 1.1.0: 1.x needs manifest `apiVersion: v1`, the generator writes `v0.1`
  (`src/fleet/deploy/manifests.py:11`). Moving to 1.x is a developer change (R3).
- **One Ankaios server per van on the VM** (ports 25561-25563): the generated manifests reuse workload names
  (`databroker`, `simulator`, …) across vans, and Ankaios keys workloads by name, so one shared server would
  overwrite vans. Each server loads its van's manifest at boot, so vans also come back after a VM restart.
- **Real-service tests** run in their own agent pod: 3 databrokers on ports 55561-55563, Zenoh, Pub/Sub emulator.
  The databrokers mount the commit's `vss/` overlay from a per-build ConfigMap made by the previous stage.
- **Extra deployer roles** beyond D6: `logging.viewer` (stream Cloud Build logs), `compute.viewer`
  (`gcloud compute ssh` reads the instance); `osAdminLogin` is bound on the VM only. Builds stage source in a
  dedicated bucket `gs://<project>-fleet-build`.
- **Image tags are immutable** in Artifact Registry; a rebuild of the same SHA reuses the existing images.
- **Jenkins plugin dependencies are not pinned** (D3 deviation): with `installLatestPlugins: false` the chart
  resolved an inconsistent set and Declarative Pipeline failed to load. Top-level plugins stay pinned; dependencies
  come from the update center for core 2.580.3, and `overwritePlugins: true` reinstalls the list on every start.
- **Jenkins listens on port 80** (`servicePort: 80`; the chart default is 8080).
- **Pipeline smoke test**: `deploy/smoke.py` waits up to 180 s for `/` and for every van `online` with a speed.

| # | File | Reason | Requirement | What ships now |
|---|---|---|---|---|
| R3 | `src/fleet/deploy/manifests.py:11` | `API_VERSION = "v0.1"`; Ankaios ≥ 1.0 needs `v1` | REQ-140 | Ankaios v0.7.0 |
| R4 | `src/fleet/demo/inject.py`, `src/fleet/vehicle/simulator.py`, `src/fleet/vehicle/publisher.py` | Root cause: kuksa-databroker 0.6.0 gives a change subscription a buffer of 1 (`databroker/src/broker.rs:1794-1813`), so a lagging subscriber silently loses notifications. (1) The injected `ACCEL` was overwritten by the simulator 10 ms later and the detector never saw it; (2) the publisher built the hazard message from notifications and, when the type notification was dropped, published `none` with severity 3 (captured in-cluster). Before: 12 of 24 in-cluster runs of `test_req130_…[real]` failed. **Fixed 2026-12-02, approved by the user (option 2 and fix 2), test-first, assertion unchanged:** injection goes through the simulator and is held 1 s sim time (REQ-121 AC2); the publisher reads the hazard back and uses it when T0 matches (REQ-072 AC3). After: 20 of 20 in-cluster runs 20/20, client p95 60-95 ms; full real suite 11 passed | REQ-121, REQ-130, REQ-072 | Branch `fix/r4-hazard-injection` |
| R5 | `src/fleet/vehicle/twin_kuksa.py:63` | Follow-up for the remaining limit: a hazard that lasts one tick and loses a notification can still be missed. The v2 `SubscribeRequest` has `buffer_size` (databroker allows up to 1000, `broker.rs:40`), but kuksa-client 0.6.0 doesn't expose it: `subscribe_current_values` builds `SubscribeRequest(signal_paths=paths)` only (`kuksa_client/grpc/__init__.py:888-893`). Options: call `client_stub_v2.Subscribe` with a buffer size, or upstream a parameter to kuksa-client | REQ-072, REQ-074 | Not needed for CD |
| R6 | `pyproject.toml:33-35` | No package data: a regular `pip install .` leaves out `contracts/schemas/*.json`, so every image crashed on import (`FileNotFoundError …/site-packages/contracts/schemas/telemetry.json`, Jenkins build 6, 2026-12-02). CI and local only use `-e`. Fix: declare `contracts/schemas/*.json` as package data | REQ-140, REQ-143 | Dockerfiles install editable; Cloud Build step `import-check` imports each entry point from `/tmp` before pushing (verified: fails on the old Dockerfiles, passes on the new) |
| R7 | `src/fleet/pipeline/transforms.py:44` | `read_pubsub` pulls with `timeout=10`; on real Pub/Sub an empty pull raises `DeadlineExceeded` instead of returning nothing, so the CronJob fails (seen on an empty subscription, 2026-12-02); draining should stop on an empty or timed-out pull | REQ-143 (pipeline) | CronJob runs and fails; doesn't block the cloud deploy or smoke test |

## 9. Files

`Jenkinsfile`, `.gcloudignore`, `deploy/Dockerfile` (base pinned, routes copied), `deploy/cloud.Dockerfile`,
`deploy/pipeline.Dockerfile`, `deploy/cloudbuild.yaml`, `deploy/k8s/{bootstrap,fleet}.yaml`,
`deploy/jenkins/values.yaml`, `deploy/vm/{startup,deploy-vans}.sh`, `deploy/smoke.py`, `deploy/setup.sh`,
`deploy/teardown.sh`, `docs/v2-runbook.md`.
