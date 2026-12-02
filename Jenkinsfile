// REQ-143 continuous deployment: every green commit on master goes live (specs/v2-devops-plan.md).
// Job and triggers (githubPush + pollSCM fallback) are defined in deploy/jenkins/values.yaml.

PYTHON_IMAGE = 'mcr.microsoft.com/playwright/python:v1.65.1-noble@sha256:0ab41a37431309d72b7a26f40ef1fdb464a62740196b2143965a2f59dc090409'
GCLOUD_IMAGE = 'gcr.io/google.com/cloudsdktool/google-cloud-cli:594.0.1@sha256:a93b21b913b5707798577fdc0c1ec6487c045cd4993f4c1d162f2191af4a4e15'
SLIM_IMAGE = 'python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016'
DATABROKER_IMAGE = 'ghcr.io/eclipse-kuksa/kuksa-databroker:0.6.0'
ZENOH_IMAGE = 'eclipse/zenoh:1.10.2@sha256:1885c59e7df9f38f73cc3ec0ba5b8efccb566b059a9ae3dd9c3095dcf760b86f'
EMULATOR_IMAGE = 'gcr.io/google.com/cloudsdktool/google-cloud-cli@sha256:3989a42372d3b984bade6db02213d456d94a0ba3765e8b744b95c4188b6fcc89'

def ctr(String name, String image, String cpu, String mem, String extra = '') {
  return """
  - name: ${name}
    image: ${image}
    resources: {requests: {cpu: ${cpu}, memory: ${mem}}, limits: {memory: ${mem}}}${extra}"""
}

SLEEPER = '\n    command: [sleep]\n    args: [infinity]'

def pod(String containers, String volumes = '') {
  return "apiVersion: v1\nkind: Pod\nspec:\n  serviceAccountName: jenkins-agent\n  containers:${containers}${volumes}\n"
}

def ciPod() {
  return pod(ctr('python', PYTHON_IMAGE, '1', '3Gi', SLEEPER) + ctr('gcloud', GCLOUD_IMAGE, '100m', '512Mi', SLEEPER))
}

def realPod(String build) {
  def brokers = (1..3).collect { i ->
    ctr("databroker-${i}", DATABROKER_IMAGE, '50m', '128Mi', """
    args: [--insecure, --port, '5556${i}', --vss, '/vss_release_5.1.json,/overlay/overlay.json']
    volumeMounts: [{name: vss, mountPath: /overlay, readOnly: true}]""")
  }.join('')
  return pod(
    ctr('python', PYTHON_IMAGE, '1', '2Gi', SLEEPER) +
    ctr('gcloud', GCLOUD_IMAGE, '100m', '512Mi', SLEEPER) + brokers +
    ctr('zenoh', ZENOH_IMAGE, '50m', '128Mi') +
    ctr('pubsub', EMULATOR_IMAGE, '200m', '768Mi', """
    command: [gcloud, beta, emulators, pubsub, start, --host-port=0.0.0.0:8085, --project=fleet-local]"""),
    "\n  volumes:\n  - name: vss\n    configMap: {name: vss-${build}}")
}

def deployPod() {
  return pod(ctr('gcloud', GCLOUD_IMAGE, '200m', '512Mi', SLEEPER) + ctr('python', SLIM_IMAGE, '100m', '256Mi', SLEEPER))
}

// Later stages run on new pods: check out the tested SHA, not the branch head (a push may have landed since).
def checkoutSha() {
  checkout([$class: 'GitSCM', branches: [[name: env.SHA]], userRemoteConfigs: scm.userRemoteConfigs])
}

// Applies the manifest printed by `manifest` (cat of the file, or git show of an older SHA) with image `sha`.
def applyCloud(String sha, String manifest) {
  sh """
    ${manifest} | sed -e "s|@PROJECT@|\$PROJECT|g" -e "s|@REGISTRY@|\$REGISTRY|g" -e "s|@SHA@|${sha}|g" \
        -e "s|@BUILD@|\$BUILD_NUMBER|g" -e "s|@DEPLOYED_AT@|\$(date -u +%FT%TZ)|g" \
        -e "s|@DASHBOARD_IP@|\$DASHBOARD_IP|g" -e "s|@ZENOH_IP@|\$ZENOH_IP|g" | kubectl apply -f -
    kubectl -n fleet rollout status deploy/fleet-cloud --timeout=300s
  """
}

def installVenvs() {
  sh '''
    pip install -q virtualenv==21.15.14
    python -m virtualenv -q .venv && .venv/bin/pip install -q -e ".[dev,real]"
    python -m virtualenv -q .venv-pipeline && .venv-pipeline/bin/pip install -q -e ".[dev,pipeline]"
  '''
}

def deployVans(String sha) {
  container('python') {
    sh """
      pip install -q pyyaml==6.0.3
      rm -rf out/ankaios && PYTHONPATH=src:. python -m fleet.deploy.manifests --out out/ankaios \
        --image ${env.REGISTRY}/vehicle:${sha} --zenoh tcp/${env.ZENOH_IP}:7447
    """
  }
  sh """
    SSH="gcloud compute ssh ${env.VM} --zone ${env.ZONE} --project ${env.PROJECT} --tunnel-through-iap --quiet"
    \$SSH --command 'rm -rf /tmp/fleet && mkdir -p /tmp/fleet'
    gcloud compute scp --recurse --zone ${env.ZONE} --project ${env.PROJECT} --tunnel-through-iap --quiet \
      out/ankaios vss deploy/vm/startup.sh deploy/vm/deploy-vans.sh ${env.VM}:/tmp/fleet/
    \$SSH --command 'sudo rm -rf /opt/fleet/ankaios/*.yaml /opt/fleet/vss && sudo mkdir -p /opt/fleet/ankaios \
      && sudo cp /tmp/fleet/ankaios/*.yaml /opt/fleet/ankaios/ && sudo cp -r /tmp/fleet/vss /opt/fleet/vss \
      && sudo bash /tmp/fleet/startup.sh && sudo bash /tmp/fleet/deploy-vans.sh ${env.REGISTRY}/vehicle:${sha} ${sha} ${env.BUILD_NUMBER}'
  """
}

pipeline {
  agent none
  options {
    skipDefaultCheckout()
    disableConcurrentBuilds()
    timeout(time: 30, unit: 'MINUTES')
    buildDiscarder(logRotator(numToKeepStr: '30'))
  }
  environment {
    PROJECT = 'project-f2995e59-f5d2-491f-ba8'
    ZONE = 'us-central1-a'
    REGISTRY = 'us-central1-docker.pkg.dev/project-f2995e59-f5d2-491f-ba8/fleet'
    VM = 'fleet-vans'
  }
  stages {
    stage('test') {
      agent { kubernetes { yaml ciPod(); defaultContainer 'python' } }
      stages {
        stage('checkout') {
          steps {
            script {
              env.SHA = checkout(scm).GIT_COMMIT
              currentBuild.description = env.SHA.take(12)
            }
          }
        }
        stage('install') { steps { installVenvs() } }
        stage('lint') { steps { sh '.venv/bin/ruff check . && .venv/bin/ruff format --check .' } }
        stage('unit + standin') { steps { sh '.venv/bin/pytest -m "not real" --ignore=tests/pipeline' } }
        stage('pipeline tests') { steps { sh '.venv-pipeline/bin/pytest tests/pipeline -m "not real"' } }
        stage('stage vss overlay') {
          steps {
            container('gcloud') {
              sh 'kubectl -n jenkins create configmap vss-$BUILD_NUMBER --from-file=vss/ --dry-run=client -o yaml | kubectl apply -f -'
            }
          }
        }
      }
    }
    stage('real-service tests') {
      agent { kubernetes { yaml realPod(env.BUILD_NUMBER); defaultContainer 'python' } }
      environment { FLEET_REQUIRE_REAL = '1' }
      steps {
        checkoutSha()
        installVenvs()
        sh '.venv/bin/python scripts/wait_for_services.py'
        sh '.venv/bin/pytest -m real --ignore=tests/pipeline'
        sh '.venv-pipeline/bin/pytest tests/pipeline -m real'
      }
      post {
        always { container('gcloud') { sh 'kubectl -n jenkins delete configmap vss-$BUILD_NUMBER --ignore-not-found' } }
      }
    }
    stage('deliver') {
      agent { kubernetes { yaml deployPod(); defaultContainer 'gcloud' } }
      stages {
        stage('build + push') {
          steps {
            checkoutSha()
            script {
              env.DASHBOARD_IP = sh(returnStdout: true, script: "kubectl -n fleet get configmap fleet-deploy-env -o jsonpath='{.data.DASHBOARD_IP}'").trim()
              env.ZENOH_IP = sh(returnStdout: true, script: "kubectl -n fleet get configmap fleet-deploy-env -o jsonpath='{.data.ZENOH_IP}'").trim()
            }
            // Built once per SHA: a rebuild of the same commit reuses the images (tags are immutable).
            sh '''
              if gcloud artifacts docker images describe $REGISTRY/cloud:$SHA --project $PROJECT >/dev/null 2>&1; then
                echo "images for $SHA already in Artifact Registry"
              else
                gcloud builds submit . --project $PROJECT --region us-central1 --config deploy/cloudbuild.yaml \
                  --substitutions _REGISTRY=$REGISTRY,_SHA=$SHA --gcs-source-staging-dir gs://$PROJECT-fleet-build/source \
                  --service-account projects/$PROJECT/serviceAccounts/fleet-builder@$PROJECT.iam.gserviceaccount.com
              fi
            '''
          }
        }
        stage('deploy cloud') {
          steps {
            script {
              // Last SHA that passed the smoke test; written only by the record stage.
              env.PREV_SHA = sh(returnStdout: true, script: "kubectl -n fleet get deploy fleet-cloud -o jsonpath='{.metadata.annotations.fleet/live-sha}' 2>/dev/null || true").trim()
              env.DEPLOYED = '1'
            }
            applyCloud(env.SHA, 'cat deploy/k8s/fleet.yaml')
          }
        }
        stage('deploy vans') { steps { deployVans(env.SHA) } }
        stage('smoke') { steps { container('python') { sh 'python deploy/smoke.py http://$DASHBOARD_IP' } } }
        stage('record') {
          steps {
            sh '''
              kubectl -n fleet annotate deploy/fleet-cloud --overwrite fleet/live-sha=$SHA \
                fleet/live-build=$BUILD_NUMBER fleet/live-at=$(date -u +%FT%TZ)
            '''
            echo "live: sha ${env.SHA} build ${env.BUILD_NUMBER} dashboard http://${env.DASHBOARD_IP}"
          }
        }
      }
      post {
        failure {
          script {
            if (env.DEPLOYED == '1' && env.PREV_SHA) {
              echo "rolling back to ${env.PREV_SHA}"
              // The last good SHA's own manifest, not `rollout undo`: the previous revision may be a failed one.
              applyCloud(env.PREV_SHA, "git -c safe.directory='*' show ${env.PREV_SHA}:deploy/k8s/fleet.yaml")
              deployVans(env.PREV_SHA)
              container('python') { sh 'python deploy/smoke.py http://$DASHBOARD_IP' }
            }
          }
        }
      }
    }
  }
}
