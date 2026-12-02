# Beam pipeline in its own image: apache-beam needs protobuf < 7, kuksa-client needs >= 7.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY contracts ./contracts
COPY config ./config
# Editable: a regular install leaves out contracts/schemas/*.json (no package data in pyproject, R6).
RUN pip install --no-cache-dir -e ".[pipeline]"
ENTRYPOINT ["python", "-m", "fleet.pipeline"]
