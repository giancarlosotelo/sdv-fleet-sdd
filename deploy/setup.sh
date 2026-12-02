#!/bin/bash
# Builds the REQ-143 deployment from an empty project; re-running changes nothing (specs/v2-devops-plan.md).
# Needs: gcloud, kubectl, helm, gh. The repo is public, so Jenkins clones without a token.
set -euo pipefail
cd "$(dirname "$0")/.."

PROJECT=project-f2995e59-f5d2-491f-ba8
REGION=us-central1
ZONE=us-central1-a
CLUSTER=fleet
NODE_TYPE=e2-standard-4  # Spot; one node fits Jenkins, one build agent and the fleet pods
NODE_DISK_GB=30
MAX_NODES=2
VM=fleet-vans
VM_TYPE=e2-small
VM_DISK_GB=10
REPO=fleet
BUCKET=$PROJECT-fleet-build
BUDGET_CAD=95
JENKINS_CHART=5.14.8

g() { gcloud --project "$PROJECT" --quiet "$@"; }
has() { "$@" >/dev/null 2>&1; }
sa() { echo "$1@$PROJECT.iam.gserviceaccount.com"; }
wi() { echo "serviceAccount:$PROJECT.svc.id.goog[$1]"; }
bind() { g projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$(sa "$1")" --role "$2" --condition None >/dev/null; }
step() { echo "== $*"; }

step APIs
g services enable container.googleapis.com compute.googleapis.com artifactregistry.googleapis.com \
  cloudbuild.googleapis.com pubsub.googleapis.com iap.googleapis.com iam.googleapis.com \
  billingbudgets.googleapis.com oslogin.googleapis.com

step budget
ACCOUNT=$(gcloud billing projects describe "$PROJECT" --format='value(billingAccountName)' | cut -d/ -f2)
if ! gcloud billing budgets list --billing-account "$ACCOUNT" --format='value(displayName)' | grep -qx fleet-v2; then
  gcloud billing budgets create --billing-account "$ACCOUNT" --display-name fleet-v2 \
    --budget-amount "${BUDGET_CAD}CAD" --filter-projects "projects/$PROJECT" \
    --threshold-rule percent=0.3 --threshold-rule percent=0.6 --threshold-rule percent=0.9
fi

step addresses
for ip in jenkins-ip dashboard-ip; do
  has g compute addresses describe $ip --region $REGION || g compute addresses create $ip --region $REGION
done
has g compute addresses describe zenoh-ip --region $REGION ||
  g compute addresses create zenoh-ip --region $REGION --subnet default
JENKINS_IP=$(g compute addresses describe jenkins-ip --region $REGION --format='value(address)')
DASHBOARD_IP=$(g compute addresses describe dashboard-ip --region $REGION --format='value(address)')
ZENOH_IP=$(g compute addresses describe zenoh-ip --region $REGION --format='value(address)')

step artifact registry
has g artifacts repositories describe $REPO --location $REGION ||
  g artifacts repositories create $REPO --repository-format docker --location $REGION --immutable-tags
POLICY=$(mktemp)
cat > "$POLICY" <<'JSON'
[{"name": "delete-old", "action": {"type": "Delete"}, "condition": {"tagState": "ANY", "olderThan": "1d"}},
 {"name": "keep-last-5", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 5}}]
JSON
g artifacts repositories set-cleanup-policies $REPO --location $REGION --policy "$POLICY" --no-dry-run >/dev/null
rm -f "$POLICY"

step build bucket
has gcloud storage buckets describe "gs://$BUCKET" ||
  gcloud storage buckets create "gs://$BUCKET" --project "$PROJECT" --location $REGION --uniform-bucket-level-access

step pubsub
for t in telemetry hazards; do
  has g pubsub topics describe $t || g pubsub topics create $t
  has g pubsub subscriptions describe pipeline-$t ||
    g pubsub subscriptions create pipeline-$t --topic $t --ack-deadline 60
done

step service accounts
for s in fleet-deployer fleet-builder fleet-cloud fleet-pipeline fleet-vans; do
  has g iam service-accounts describe "$(sa $s)" || g iam service-accounts create $s
done
bind fleet-deployer roles/cloudbuild.builds.editor
bind fleet-deployer roles/logging.viewer
bind fleet-deployer roles/compute.viewer
bind fleet-deployer roles/iap.tunnelResourceAccessor
bind fleet-builder roles/logging.logWriter
bind fleet-cloud roles/pubsub.editor  # the app creates topics and subscriptions at runtime
bind fleet-vans roles/logging.logWriter
for pair in fleet-builder:roles/artifactregistry.writer fleet-deployer:roles/artifactregistry.reader \
            fleet-vans:roles/artifactregistry.reader; do
  g artifacts repositories add-iam-policy-binding $REPO --location $REGION \
    --member "serviceAccount:$(sa "${pair%%:*}")" --role "${pair#*:}" >/dev/null
done
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$(sa fleet-deployer)" \
  --role roles/storage.objectAdmin >/dev/null
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$(sa fleet-deployer)" \
  --role roles/storage.legacyBucketReader >/dev/null  # builds submit reads the bucket (storage.buckets.get)
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$(sa fleet-builder)" \
  --role roles/storage.objectViewer >/dev/null
for s in fleet-builder fleet-vans; do
  g iam service-accounts add-iam-policy-binding "$(sa $s)" --member "serviceAccount:$(sa fleet-deployer)" \
    --role roles/iam.serviceAccountUser >/dev/null
done
for t in telemetry hazards; do
  g pubsub subscriptions add-iam-policy-binding pipeline-$t --member "serviceAccount:$(sa fleet-pipeline)" \
    --role roles/pubsub.subscriber >/dev/null
done

step firewall
has g compute firewall-rules describe fleet-allow-iap-ssh ||
  g compute firewall-rules create fleet-allow-iap-ssh --network default --direction INGRESS \
    --source-ranges 35.235.240.0/20 --allow tcp:22 --target-tags fleet-vans

step VM
if has g compute instances describe $VM --zone $ZONE; then
  g compute instances add-metadata $VM --zone $ZONE --metadata-from-file startup-script=deploy/vm/startup.sh
else
  g compute instances create $VM --zone $ZONE --machine-type $VM_TYPE \
    --image-family debian-12 --image-project debian-cloud \
    --boot-disk-size ${VM_DISK_GB}GB --boot-disk-type pd-balanced \
    --service-account "$(sa fleet-vans)" --scopes cloud-platform --tags fleet-vans \
    --metadata enable-oslogin=TRUE --metadata-from-file startup-script=deploy/vm/startup.sh
fi
g compute instances add-iam-policy-binding $VM --zone $ZONE --member "serviceAccount:$(sa fleet-deployer)" \
  --role roles/compute.osAdminLogin >/dev/null

step cluster
has g container clusters describe $CLUSTER --zone $ZONE ||
  g container clusters create $CLUSTER --zone $ZONE --release-channel regular \
    --workload-pool "$PROJECT.svc.id.goog" --machine-type $NODE_TYPE --spot \
    --num-nodes 1 --enable-autoscaling --min-nodes 1 --max-nodes $MAX_NODES \
    --disk-type pd-balanced --disk-size $NODE_DISK_GB \
    --logging SYSTEM,WORKLOAD --monitoring SYSTEM --no-enable-managed-prometheus
g container clusters get-credentials $CLUSTER --zone $ZONE
for m in jenkins/jenkins-agent:fleet-deployer fleet/fleet-cloud:fleet-cloud fleet/fleet-pipeline:fleet-pipeline; do
  g iam service-accounts add-iam-policy-binding "$(sa "${m#*:}")" --member "$(wi "${m%%:*}")" \
    --role roles/iam.workloadIdentityUser >/dev/null
done

step kubernetes bootstrap
kubectl apply -f deploy/k8s/bootstrap.yaml
kubectl -n fleet create configmap fleet-deploy-env --from-literal "DASHBOARD_IP=$DASHBOARD_IP" \
  --from-literal "ZENOH_IP=$ZENOH_IP" --dry-run=client -o yaml | kubectl apply -f -

step jenkins
MY_IP=$(curl -sf https://checkip.amazonaws.com)
RANGES=$(gh api meta --jq '[.hooks[] | select(contains(":") | not)] + ["'"$MY_IP"'/32"] | tojson')
helm repo add jenkins https://charts.jenkins.io >/dev/null 2>&1 || true
helm repo update jenkins >/dev/null
helm upgrade --install jenkins jenkins/jenkins --version $JENKINS_CHART --namespace jenkins \
  -f deploy/jenkins/values.yaml \
  --set controller.loadBalancerIP="$JENKINS_IP" \
  --set controller.jenkinsUrl="http://$JENKINS_IP/" \
  --set-json controller.loadBalancerSourceRanges="$RANGES" \
  --set serviceAccountAgent.annotations."iam\.gke\.io/gcp-service-account"="$(sa fleet-deployer)"
kubectl -n jenkins rollout status statefulset/jenkins --timeout 15m

echo
echo "jenkins:   http://$JENKINS_IP/  (admin; password: kubectl -n jenkins get secret jenkins -o jsonpath='{.data.jenkins-admin-password}' | base64 -d)"
echo "dashboard: http://$DASHBOARD_IP/  (live after the first green build on master)"
echo "zenoh:     tcp/$ZENOH_IP:7447 (internal)"
echo "GitHub webhook (add by hand: Settings > Webhooks, content type application/json, push events):"
echo "  payload URL: http://$JENKINS_IP/github-webhook/"
