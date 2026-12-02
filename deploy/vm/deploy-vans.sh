#!/bin/bash
# Runs on the VM as root: deploy-vans.sh IMAGE SHA BUILD, with manifests in /opt/fleet/ankaios.
set -euo pipefail
IMAGE=$1 SHA=$2 BUILD=$3
gcloud auth print-access-token | podman login -u oauth2accesstoken --password-stdin "${IMAGE%%/*}"
podman pull -q "$IMAGE"
i=0
for manifest in /opt/fleet/ankaios/veh-*.yaml; do
  van=$(basename "$manifest" .yaml) port=$((25561 + i)) i=$((i + 1))
  echo "ANK_PORT=$port" > "/opt/fleet/ankaios/$van.env"
  systemctl reset-failed "ank-server@$van" "ank-agent@$van" 2>/dev/null || true
  systemctl enable --now "ank-server@$van" "ank-agent@$van"
  for _ in $(seq 30); do ank --insecure -s "http://127.0.0.1:$port" get state >/dev/null 2>&1 && break; sleep 1; done
  ank --insecure -s "http://127.0.0.1:$port" apply "$manifest"
done
printf 'sha=%s\nbuild=%s\ndeployed_at=%s\n' "$SHA" "$BUILD" "$(date -u +%FT%TZ)" > /opt/fleet/DEPLOYED
