# Vehicle workloads (simulator, detector, publisher); Ankaios picks the role via commandArgs.
# Needs .cache/routes in the context: deploy/cloudbuild.yaml fetches it, locally `fleet-demo` does.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY contracts ./contracts
COPY config ./config
RUN pip install --no-cache-dir ".[real]"
COPY .cache/routes ./.cache/routes
ENTRYPOINT ["python", "-m", "fleet.vehicle"]
