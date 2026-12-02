#!/bin/bash
# Removes everything deploy/setup.sh created, then fails if anything is left (specs/v2-devops-plan.md D7).
# Leaves the project's other Pub/Sub topics alone.
set -uo pipefail
cd "$(dirname "$0")/.."

PROJECT=project-f2995e59-f5d2-491f-ba8
REGION=us-central1
ZONE=us-central1-a
CLUSTER=fleet
VM=fleet-vans
REPO=fleet
BUCKET=$PROJECT-fleet-build
GITHUB_REPO=giancarlosotelo/sdv-fleet-sdd
SAS="fleet-deployer fleet-builder fleet-cloud fleet-pipeline fleet-vans"

g() { gcloud --project "$PROJECT" --quiet "$@"; }
has() { "$@" >/dev/null 2>&1; }
sa() { echo "$1@$PROJECT.iam.gserviceaccount.com"; }
step() { echo "== $*"; }

step github webhook
JENKINS_IP=$(g compute addresses describe jenkins-ip --region $REGION --format='value(address)' 2>/dev/null)
if [ -n "$JENKINS_IP" ]; then
  for id in $(gh api "repos/$GITHUB_REPO/hooks" --jq ".[] | select(.config.url == \"http://$JENKINS_IP/github-webhook/\") | .id"); do
    gh api -X DELETE "repos/$GITHUB_REPO/hooks/$id"
  done
fi

step kubernetes load balancers and volumes
if has g container clusters describe $CLUSTER --zone $ZONE; then
  g container clusters get-credentials $CLUSTER --zone $ZONE
  helm uninstall jenkins --namespace jenkins --wait 2>/dev/null
  kubectl delete namespace fleet jenkins --wait --timeout 10m --ignore-not-found
  step cluster
  g container clusters delete $CLUSTER --zone $ZONE
fi

step VM, addresses, firewall
has g compute instances describe $VM --zone $ZONE && g compute instances delete $VM --zone $ZONE
for ip in jenkins-ip dashboard-ip zenoh-ip; do
  has g compute addresses describe $ip --region $REGION && g compute addresses delete $ip --region $REGION
done
has g compute firewall-rules describe fleet-allow-iap-ssh && g compute firewall-rules delete fleet-allow-iap-ssh

step artifact registry and build bucket
has g artifacts repositories describe $REPO --location $REGION && g artifacts repositories delete $REPO --location $REGION
has gcloud storage buckets describe "gs://$BUCKET" && gcloud storage rm --recursive "gs://$BUCKET" --quiet

step pubsub
for t in telemetry hazards; do
  for s in $(g pubsub topics list-subscriptions $t --format='value(.)' 2>/dev/null); do
    g pubsub subscriptions delete "$s"
  done
  has g pubsub topics describe $t && g pubsub topics delete $t
done

step service accounts
for s in $SAS; do
  for role in $(g projects get-iam-policy "$PROJECT" --flatten bindings[].members \
      --filter "bindings.members:serviceAccount:$(sa $s)" --format 'value(bindings.role)'); do
    g projects remove-iam-policy-binding "$PROJECT" --member "serviceAccount:$(sa $s)" --role "$role" --condition None >/dev/null
  done
  has g iam service-accounts describe "$(sa $s)" && g iam service-accounts delete "$(sa $s)"
done

step budget
ACCOUNT=$(gcloud billing projects describe "$PROJECT" --format='value(billingAccountName)' | cut -d/ -f2)
for b in $(gcloud billing budgets list --billing-account "$ACCOUNT" --filter 'displayName=fleet-v2' --format 'value(name)'); do
  gcloud billing budgets delete "$b" --quiet
done

step leftover disks and load balancer pieces
for d in $(g compute disks list --filter "name~^(gke-$CLUSTER-|pvc-)" --format 'value(name,zone.basename())' | tr '\t' ':'); do
  g compute disks delete "${d%%:*}" --zone "${d#*:}"
done

step check
left=0
show() { out=$("$@" 2>/dev/null); [ -z "$out" ] || { echo "LEFT: $*"; echo "$out"; left=1; }; }
show g container clusters list --format 'value(name)'
show g compute instances list --format 'value(name)'
show g compute disks list --format 'value(name)'
show g compute addresses list --format 'value(name)'
show g compute forwarding-rules list --format 'value(name)'
show g compute target-pools list --format 'value(name)'
show g compute backend-services list --format 'value(name)'
show g compute health-checks list --format 'value(name)'
show g compute firewall-rules list --filter 'name~^(fleet-|k8s-|gke-)' --format 'value(name)'
show g artifacts repositories list --location $REGION --format 'value(name)'
show g pubsub topics list --filter 'name~/topics/(telemetry|hazards)$' --format 'value(name)'
show g pubsub subscriptions list --filter 'topic~/topics/(telemetry|hazards)$' --format 'value(name)'
show g iam service-accounts list --filter 'email~^fleet-' --format 'value(email)'
show gcloud storage ls --project "$PROJECT" "gs://$BUCKET"
[ $left = 0 ] && echo "teardown complete: nothing left" || { echo "teardown incomplete" >&2; exit 1; }
