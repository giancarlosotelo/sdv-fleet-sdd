---
name: devops-delivery
description: Plan and build the CI/CD pipeline and cloud deployment (Jenkins on GKE, Artifact Registry, Pub/Sub, Dataflow) using the DevOps practices of Valente, Software Engineering, Ch 10. Use when asked to set up CI/CD, a Jenkinsfile, a deployment, infrastructure scripts, a rollback, or a teardown.
---

# DevOps Delivery

Delivery is part of the product, not a step after it. This skill turns the DevOps practices of Valente, *Software Engineering: A Modern Approach* (softengbook.org), Ch 10, into rules the pipeline must meet. Its tools follow the course's Jenkins lab: Jenkins on GKE installed with Helm, Kubernetes pod agents, a `Jenkinsfile` read from the repository, and a GitHub webhook.

## Scope: delivery first

This skill changes how the code is built, tested, shipped and run. It does not change what the code does.

- **Allowed:** `Jenkinsfile`, `deploy/` (Dockerfiles, Helm values, Kubernetes manifests, setup and teardown scripts), `docs/` for runbooks, and the deploy section of the spec.
- **Small enablement changes in `src/`:** only to make the existing code deployable (read a host, port or project id from an environment variable, or add a flag that turns a part off). Each one must:
  - keep the current default, so local runs and existing tests behave exactly as before;
  - be a few lines, with no new behavior, dependency or module;
  - be written first as an acceptance criterion under the deploy requirement, then as a failing test, then as code (the `tdd` loop).
  Example already in place: `FLEET_PUBSUB_PROJECT` selects a real Pub/Sub project (REQ-143 AC1); `fleet-demo --no-vans` runs the cloud side alone (REQ-143 AC2).
- **Not allowed:** new features, new sinks or runners (for example a Dataflow runner or a BigQuery sink), changes to `contracts/` or `config/`, and any test change other than adding the enablement tests. If a deployment needs one of these, STOP. Write it as a request for the developers, with the file, the reason and the requirement it affects, and design around it until it lands.

## Delivery principles (Ch 10.1, Humble and Farley)

| # | Principle | What it means for this pipeline |
|---|---|---|
| P1 | Repeatable, reliable delivery | Deploying is one action: a push to `main`. Running the pipeline twice gives the same result |
| P2 | Automate as much as possible | Cluster, registry, service accounts, Jenkins, job, deploy, smoke test, rollback and teardown are all scripts. A manual step is allowed only for one-time bootstrap, and it is written in the runbook |
| P3 | Everything in version control | Jenkinsfile, Helm values, manifests, scripts and resource sizes are in the repository. Only secret values live outside it |
| P4 | If it hurts, do it often | Integrate to `main` at least daily. Deploy on every green commit, not in big batches |
| P5 | Done means deployable | A change is done when it passed the pipeline and is live, not when it works on a laptop |
| P6 | Everyone owns delivery | The pipeline result is visible on every commit in GitHub. A red `main` is fixed before any new work |

## Delivery Gate (MANDATORY)

Before writing any pipeline or infrastructure file, write a delivery plan (in `specs/`) that answers every item below. For each: the decision, the evidence (file, command, number) and PASS or FAIL. Do not write files until every item is PASS, or N/A with a one-line reason.

| # | Item | The plan must state | Ch 10 |
|---|---|---|---|
| D1 | **Branching and trigger** | Trunk-based development: short-lived branches (at most a day) merged to `main`. The existing pull-request CI stays. Jenkins starts on GitHub's push webhook (`githubPush()`); polling only as a fallback | 10.2, 10.3 |
| D2 | **Stages, fail fast** | Ordered stages, cheapest first: lint, unit tests, real-service tests, build image, push, deploy, smoke test. Any failure stops the pipeline. Target under 10 minutes to a deployable image; record the measured time | 10.3 |
| D3 | **One immutable artifact** | Build the image once, tag it with the git commit SHA, deploy that exact image. Never `:latest`. Base images and dependencies pinned. The image the tests passed on is the one that ships | 10.3, P1 |
| D4 | **Deployment mode** | Continuous deployment: every green commit on `main` goes live without a human. Rolling update. A smoke test on the live endpoint after each deploy. If the smoke test fails, the pipeline rolls back to the previous SHA by itself and fails the build | 10.4 |
| D5 | **Release flags** | Unfinished features reach `main` hidden behind a flag read from configuration (environment variable or ConfigMap), not commented out or kept on a branch. Each flag names its owner and is removed once the feature ships | 10.4 |
| D6 | **Secrets and access** | No secret in the repository or the Jenkinsfile. Jenkins requires login (no anonymous access). The deployer service account has only the roles it uses. Prefer Workload Identity; if a key file is used, it is a Jenkins credential and is deleted at teardown | P3 |
| D7 | **Cost and lifetime** | Every resource has an explicit size: machine type, Spot where possible, CPU and memory requests, replica counts, Dataflow worker count and type, autoscaling caps. A budget alert. A planned end date and a teardown script that removes everything the setup script created (including disks and load balancers left by Kubernetes), with a check that nothing is left | P2 |
| D8 | **Traceability** | Every deploy records the build number, commit SHA and time. Anyone can find which commit is live, where its logs are, and how to roll back | P6 |

Gate rules:

- **STOP on FAIL.** Report the failing items and a proposal; wait for the user.
- If a requirement in the spec (for example REQ-143) cannot be met without changing code, mark it FAIL, list the code changes needed (see Scope), and propose what can ship now.
- Re-check the gate after the files are written: every item must be traceable to a file or a command output.

## Pipeline shape (Jenkins)

```text
GitHub push to main ──webhook──▶ Jenkins (GKE, Helm)
  └─ Kubernetes pod agent (python + gcloud/kubectl containers)
       lint ▶ unit tests ▶ real-service tests ▶ build image (SHA) ▶ push to Artifact Registry
            ▶ deploy (kubectl apply / rollout status) ▶ smoke test ──fail──▶ rollout undo, build fails
            ▶ record deploy (SHA, build, time)
```

- Declarative `Jenkinsfile` at the repository root, loaded with "Pipeline script from SCM".
- Agents are pods defined in the Jenkinsfile, so tool versions are in version control too.
- Image builds run in Cloud Build or Kaniko (no Docker daemon inside the agent).
- `kubectl apply`, not delete and create, so external IPs survive.

## Anti-patterns

| Anti-pattern | Why it breaks Ch 10 |
|---|---|
| Long-lived feature branches | Merge hell and knowledge silos (10.3) |
| A deploy step someone runs by hand | Not repeatable (P1, P2) |
| `:latest` tags, unpinned versions | The deployed artifact is not the tested one; "works on my machine" (10.3) |
| Skipping or deleting tests to get green | `main` stops being deployable (P5) |
| Secrets in Jenkinsfile, values files or scripts | Leaks with the repository (P3) |
| Clicking resources into existing in the console | Cannot be rebuilt or torn down (P2, P3) |
| No teardown | The bill keeps running after the demo (D7) |
| Editing application code to make a deploy work | Outside this skill's scope; ask the developers |

## Done When

- [ ] Delivery plan in `specs/` with D1–D8 all PASS or N/A with a reason
- [ ] Setup script builds everything from an empty project; re-running it changes nothing
- [ ] A push to `main` runs the full pipeline and the change is live without manual steps (show the Jenkins build log)
- [ ] A deliberately failing smoke test rolls back to the previous SHA (show it)
- [ ] Teardown removes everything; `gcloud` listing commands show nothing left (show the output)
- [ ] Runbook in `docs/` covers: one-time bootstrap, where the live URL is, how to roll back, how to tear down, cost per day
- [ ] Measured: time from push to live, and cost per day
