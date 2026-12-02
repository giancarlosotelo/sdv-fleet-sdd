# V2 runbook: REQ-143 cloud deployment

Plan and decisions: `specs/v2-devops-plan.md`. Project `project-f2995e59-f5d2-491f-ba8`, `us-central1-a`.

## One-time bootstrap

1. Tools: `gcloud`, `gke-gcloud-auth-plugin`, `kubectl`, `helm`, `gh`; `gcloud auth login` and
   `gcloud auth application-default login`. No GitHub token: the repo is public.
2. `deploy/setup.sh`. It prints the Jenkins and dashboard URLs and the webhook payload URL. Re-running it changes nothing.
3. GitHub > Settings > Webhooks > Add: payload URL `http://<jenkins-ip>/github-webhook/`, content type
   `application/json`, "Just the push event".
4. Merge to `master`. The first green build makes the dashboard live.

## Where things are

| What | Where |
|---|---|
| Dashboard | `http://<dashboard-ip>/`: `gcloud compute addresses describe dashboard-ip --region us-central1 --format='value(address)'` |
| Jenkins | `http://<jenkins-ip>/`, user `admin`, password: `kubectl -n jenkins get secret jenkins -o jsonpath='{.data.jenkins-admin-password}' \| base64 -d`. Reachable only from GitHub's hook ranges and the IP that ran setup; re-run setup after your IP changes |
| Live commit (cloud) | `kubectl -n fleet get deploy fleet-cloud -o jsonpath='{.metadata.annotations}'` (`fleet/live-sha`, `fleet/live-build`, `fleet/live-at`: last SHA that passed the smoke test) |
| Live commit (vans) | `gcloud compute ssh fleet-vans --zone us-central1-a --tunnel-through-iap --command 'cat /opt/fleet/DEPLOYED'` |
| Deploy history | `kubectl -n fleet rollout history deploy/fleet-cloud`; Jenkins job `fleet` (build description = SHA) |
| Cloud logs | `kubectl -n fleet logs deploy/fleet-cloud -c app` (or `-c zenoh`); Cloud Logging, resource `k8s_container`, namespace `fleet` |
| Pipeline logs | `kubectl -n fleet get jobs`; `kubectl -n fleet logs job/<job>` |
| Van logs | on the VM: `sudo podman ps`, `sudo podman logs <container>`, `journalctl -u ank-agent@veh-01` |

## Roll back by hand

Jenkins rolls back on its own when the smoke test fails. To roll back to a known SHA by hand, re-run the
Jenkins job "with the old commit" by pushing a revert to `master` (preferred: keeps P1/P5), or in an emergency:

```sh
kubectl -n fleet rollout undo deploy/fleet-cloud            # previous revision; check it was a good one in rollout history
kubectl -n fleet rollout status deploy/fleet-cloud
```

Then revert the bad commit on `master` so the next build doesn't redeploy it.

## Tear down

`deploy/teardown.sh`. It deletes the webhook, Jenkins, the cluster (after its Services and volumes, so the load
balancers and disks go too), the VM, the three addresses, the firewall rule, the image repository, the build
bucket, the `telemetry`/`hazards` topics and all their subscriptions, the service accounts and their bindings,
and the budget. It ends with a listing of every resource type and fails if anything is left.
Other Pub/Sub topics in the project are left alone.

## Cost per day

About CA$3.90/day (US$2.80): Spot e2-standard-4 node, e2-small VM, 2 static external IPs, 3 forwarding rules,
small disks. The cluster fee is covered by the GKE free tier (only cluster on the billing account). Breakdown and
worst case: `specs/v2-devops-plan.md` §5. Budget `fleet-v2` alerts at 30/60/90 % of CA$95.
