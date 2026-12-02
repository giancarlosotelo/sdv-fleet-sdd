#!/bin/bash
# VM startup script (every boot and every van deploy, idempotent): podman + Ankaios v0.7.0, one server and one agent per van.
# Ankaios v0.7 keeps the manifests' apiVersion v0.1; each van gets its own server because the
# generated manifests reuse workload names (databroker, simulator, ...) across vans.
set -euo pipefail
ANKAIOS=v0.7.0
command -v podman >/dev/null || { apt-get update -q && apt-get install -yq podman; }
if ! ank-server --version 2>/dev/null | grep -q "${ANKAIOS#v}"; then
  curl -sfL "https://github.com/eclipse-ankaios/ankaios/releases/download/$ANKAIOS/install.sh" | bash -s -- -v "$ANKAIOS"
fi
mkdir -p /opt/fleet/ankaios /opt/fleet/vss
cat > /etc/systemd/system/ank-server@.service <<'UNIT'
[Unit]
Description=Ankaios server for %i
[Service]
EnvironmentFile=/opt/fleet/ankaios/%i.env
ExecStart=/usr/local/bin/ank-server --insecure --address 127.0.0.1:${ANK_PORT} --startup-manifest /opt/fleet/ankaios/%i.yaml
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/ank-agent@.service <<'UNIT'
[Unit]
Description=Ankaios agent %i
After=ank-server@%i.service
Requires=ank-server@%i.service
[Service]
EnvironmentFile=/opt/fleet/ankaios/%i.env
RuntimeDirectory=ankaios-%i
ExecStart=/usr/local/bin/ank-agent --insecure --name %i --server-url http://127.0.0.1:${ANK_PORT} --run-folder /run/ankaios-%i
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
