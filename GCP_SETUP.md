# GCP + GitHub Actions Setup Guide
## iso-ne-demand-weather deployment

**Dr. Dave Wanik** -- Dept. Operations and Information Management -- University of Connecticut

This documents the exact steps to deploy the energy + weather collector to GCP
with CI/CD via GitHub Actions. Same architecture as myscrapers-labs: a Gen2
Cloud Function, deployed from GitHub with Workload Identity Federation (no JSON
keys), invoked hourly by Cloud Scheduler, writing CSVs to a GCS bucket.

> Open [Cloud Shell](https://shell.cloud.google.com) and paste each block.

---

## Before You Start

You need:
- A GCP account with billing enabled (free trial works)
- This GitHub repo (or your fork of `drdave-teaching/iso-ne-demand-weather`)
- The repo's default branch must be **main**
- A free [ISO-NE Web Services account](https://www.iso-ne.com/participate/support/web-services-data)

---

## Step 1 -- Variables (run this first, fill in YOUR values)

```bash
PROJECT_ID="your-gcp-project-id"
GITHUB_REPO="drdave-teaching/iso-ne-demand-weather"   # or your fork

# --- auto-derived, do not edit below ---
REGION="us-central1"
BUCKET_NAME="${PROJECT_ID}-energy-weather"
RUNTIME_SA_ID="cf-runtime"
DEPLOYER_SA_ID="cf-deployer"
WIF_POOL="gh-pool"
WIF_PROVIDER="gh-provider"
RUNTIME_SA="${RUNTIME_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOYER_SA="${DEPLOYER_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
PROJECT_NUMBER=$(gcloud projects describe "${PROJECT_ID}" --format="value(projectNumber)")
PRINCIPAL_SET="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/attribute.repository/${GITHUB_REPO}"
SCHEDULER_AGENT="service-${PROJECT_NUMBER}@gcp-sa-cloudscheduler.iam.gserviceaccount.com"
echo "Ready. Project: ${PROJECT_ID} (${PROJECT_NUMBER})"
```

---

## Step 2 -- Enable APIs

```bash
gcloud services enable \
  cloudfunctions.googleapis.com \
  run.googleapis.com \
  cloudscheduler.googleapis.com \
  artifactregistry.googleapis.com \
  iam.googleapis.com \
  iamcredentials.googleapis.com \
  cloudbuild.googleapis.com \
  eventarc.googleapis.com \
  storage.googleapis.com \
  serviceusage.googleapis.com \
  cloudresourcemanager.googleapis.com \
  pubsub.googleapis.com \
  logging.googleapis.com \
  compute.googleapis.com

echo "APIs enabled."
```

---

## Step 3 -- Create Service Accounts

```bash
gcloud iam service-accounts create "${RUNTIME_SA_ID}"  --display-name="Cloud Functions Runtime" || true
gcloud iam service-accounts create "${DEPLOYER_SA_ID}" --display-name="GitHub Deployer" || true

gcloud iam service-accounts list
```

---

## Step 4 -- Workload Identity Federation (WIF)

GitHub Actions authenticates to GCP without any stored JSON keys.

```bash
# 4a - Create WIF pool
gcloud iam workload-identity-pools create "${WIF_POOL}" \
  --location="global" \
  --display-name="GitHub Actions Pool" || true

# 4b - Create OIDC provider (NOTE: this repo's default branch is main)
gcloud iam workload-identity-pools providers create-oidc "${WIF_PROVIDER}" \
  --workload-identity-pool="${WIF_POOL}" \
  --location="global" \
  --display-name="GitHub OIDC Provider" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
  --attribute-condition="attribute.repository=='${GITHUB_REPO}' && attribute.ref=='refs/heads/main'" || true

# 4c - Allow GitHub Actions to impersonate deployer SA
gcloud iam service-accounts add-iam-policy-binding "${DEPLOYER_SA}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="${PRINCIPAL_SET}"

echo "WIF done."
```

> **Important:** the attribute-condition uses `refs/heads/main`. If you already
> have a `gh-pool`/`gh-provider` from myscrapers-labs in the same project, use a
> different provider name (e.g. `gh-provider-energy`) or update the existing
> provider's condition to allow both repos.

---

## Step 5 -- Deployer SA Roles

```bash
for ROLE in \
  roles/cloudfunctions.developer \
  roles/run.admin \
  roles/cloudscheduler.admin \
  roles/artifactregistry.writer \
  roles/serviceusage.serviceUsageAdmin; do
    gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
      --member="serviceAccount:${DEPLOYER_SA}" \
      --role="${ROLE}"
done

echo "Deployer roles done."
```

---

## Step 6 -- Service Account Relationships

```bash
gcloud iam service-accounts add-iam-policy-binding "${RUNTIME_SA}" \
  --member="serviceAccount:${DEPLOYER_SA}" \
  --role="roles/iam.serviceAccountUser"

gcloud iam service-accounts add-iam-policy-binding \
  "projects/-/serviceAccounts/${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --member="serviceAccount:${DEPLOYER_SA}" \
  --role="roles/iam.serviceAccountUser"

gcloud iam service-accounts add-iam-policy-binding "${RUNTIME_SA}" \
  --member="serviceAccount:${SCHEDULER_AGENT}" \
  --role="roles/iam.serviceAccountTokenCreator"

echo "SA relationships done."
```

---

## Step 7 -- Create Bucket

```bash
if ! gcloud storage buckets describe "gs://${BUCKET_NAME}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${BUCKET_NAME}" \
    --project="${PROJECT_ID}" \
    --location="${REGION}"
  echo "Bucket created."
else
  echo "Bucket already exists, skipping."
fi

gcloud storage buckets add-iam-policy-binding "gs://${BUCKET_NAME}" \
  --member="serviceAccount:${RUNTIME_SA}" \
  --role="roles/storage.objectAdmin"

gcloud storage buckets add-iam-policy-binding "gs://${BUCKET_NAME}" \
  --member="serviceAccount:${DEPLOYER_SA}" \
  --role="roles/storage.objectViewer"

echo "Bucket done."
```

---

## Step 8 -- GitHub Repository Variables & Secrets

Set these at: **Settings → Secrets and variables → Actions**

Run this in Cloud Shell to print the exact values to paste:

```bash
echo "PROJECT_ID        = ${PROJECT_ID}"
echo "REGION            = ${REGION}"
echo "BUCKET_NAME       = ${BUCKET_NAME}"
echo "RUNTIME_SA        = ${RUNTIME_SA}"
echo "DEPLOYER_SA       = ${DEPLOYER_SA}"
echo "WORKLOAD_IDENTITY_PROVIDER = projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/providers/${WIF_PROVIDER}"
```

**Variables tab:**

| Variable | Value |
|---|---|
| `PROJECT_ID` | Your GCP project ID |
| `REGION` | `us-central1` |
| `BUCKET_NAME` | Your GCS bucket name |
| `RUNTIME_SA` | Runtime service account email |
| `DEPLOYER_SA` | Deployer service account email |
| `WORKLOAD_IDENTITY_PROVIDER` | Full WIF provider resource name |
| `FUNCTION_NAME` | `energy-weather-collector` (default) |
| `FUNCTION_DIR` | `cloud_function/collector` (default) |

**Secrets tab** (never in Variables -- these are credentials):

| Secret | Value |
|---|---|
| `ISONE_USERNAME` | Your ISO-NE Web Services username |
| `ISONE_PASSWORD` | Your ISO-NE Web Services password |

---

## Step 9 -- Deploy

Go to the **Actions** tab on GitHub → **Deploy Collector** → **Run workflow**.
(It also auto-deploys on any push to `main` that touches `cloud_function/`.)

Green run = the function is live and Cloud Scheduler is hitting it at :05 past
every hour (America/New_York). Data lands as:

```
gs://<bucket>/ndfd/dt=YYYY-MM-DD/ndfd_HHMM.csv    # forecast snapshot per run
gs://<bucket>/isone/day=YYYY-MM-DD.csv            # hourly demand per day
```

Smoke-test it immediately without waiting for the scheduler:

```bash
gcloud scheduler jobs run energy-weather-collector-hourly --location="${REGION}"
gcloud storage ls -r "gs://${BUCKET_NAME}/"
```

---

## Troubleshooting

- **WIF auth fails in Actions** → the provider's attribute-condition must match
  this repo AND `refs/heads/main`. Check Step 4b.
- **Function 500s** → `gcloud functions logs read energy-weather-collector --gen2 --region=${REGION} --limit=50`.
  The JSON response body lists per-source errors; NDFD still writes even if
  ISO-NE credentials are missing.
- **Scheduler 403** → the tokenCreator binding from Step 6 (also re-applied by
  the workflow) hasn't propagated yet; wait a minute and re-run the job.
