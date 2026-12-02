Set up CI/CD and the cloud deployment for this repository (spec REQ-143), using the devops-delivery skill. Delivery first: only the small code changes the skill allows, nothing else in src/, tests/, contracts/ or config/.

Context:
- Google Cloud project: <PROJECT_ID>, region us-central1. You run the gcloud, kubectl and helm commands yourself from this machine (I've logged in with gcloud). Ask me once before the setup and once before the teardown, since they create and delete billed resources.
- CI/CD runs on Jenkins on GKE, set up as in our course lab (Helm chart, Kubernetes pod agents, Jenkinsfile from SCM, GitHub webhook). The GitHub Actions CI on pull requests stays as it is.
- Continuous deployment: every green commit on main goes live, with a smoke test and automatic rollback.
- Target: the vans on a VM under Ankaios, the cloud service and dashboard on GKE, real Pub/Sub, the pipeline on Dataflow.
- It runs for one week, on the smallest resources that work, then gets torn down. Credits left: about CA$95.

Steps:
1. Read the spec (REQ-140 to REQ-143), deploy/ and the entrypoints. Use the grilling skill to ask me anything you can't find in the repository, one question at a time.
2. Write the delivery plan in specs/v2-devops-plan.md and answer the skill's Delivery Gate (D1–D8). For each item that REQ-143 can't meet without code changes, list the change for the developers (file, reason, requirement) and say what can ship now.
3. Stop and show me the plan with the cost per day. Don't write any pipeline or infrastructure file until I approve it.

When you stop, add a row to measurements/dev-log.csv for each step (date, feature, stage, skill, rough minutes, tokens from /cost, defects found, rework notes).
