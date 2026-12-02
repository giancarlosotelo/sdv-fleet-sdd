# Cloud service + bridge + dashboard without vans (REQ-143 AC2, AC3); Zenoh router is a pod sidecar.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY contracts ./contracts
COPY config ./config
# Editable: a regular install leaves out contracts/schemas/*.json (no package data in pyproject, R6).
RUN pip install --no-cache-dir -e ".[real]"
COPY .cache/routes ./.cache/routes
EXPOSE 8000
ENTRYPOINT ["fleet-demo", "--no-vans", "--real-zenoh", "--real-pubsub", "--host", "0.0.0.0", "--port", "8000"]
