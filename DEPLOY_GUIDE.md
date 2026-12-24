# Vixrola-Backend — GitHub & Google Cloud Run Deploy Guide

यह guide आपके **`Vixrola/vixrola-backend`** को **Google Cloud Run** पर live करने के लिए है।

---

## Option 1: सबसे आसान — 1 command से Cloud Run पर Deploy

Google Cloud Console में **Cloud Shell** खोलें और नीचे की commands चलाएँ:

```bash
# 1) अपना Google Cloud Project ID यहाँ डालें
export PROJECT_ID="YOUR_PROJECT_ID"
export REGION="asia-south1"
export SERVICE="vixrola-backend"

gcloud config set project "$PROJECT_ID"

# 2) ज़रूरी APIs enable करें (एक बार)
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

# 3) Repo clone करें (या GitHub से ZIP upload करें)
git clone https://github.com/Vixrola/vixrola-backend.git
cd vixrola-backend

# 4) Cloud Run पर deploy करें (पहले private test mode में)
gcloud run deploy "$SERVICE" \
  --source . \
  --region "$REGION" \
  --min-instances=0 \
  --max-instances=1 \
  --concurrency=4 \
  --cpu=1 \
  --memory=1Gi \
  --timeout=90s \
  --set-env-vars="VIX_ENABLE_DOWNLOADS=0" \
  --no-allow-unauthenticated
```

Test होने के बाद public access और downloads चालू करने के लिए:

```bash
# Public HTTPS access ON
gcloud run services add-iam-policy-binding "$SERVICE" \
  --region="$REGION" \
  --member="allUsers" \
  --role="roles/run.invoker"

# Downloads ON (verify करने के बाद ही करें)
gcloud run services update "$SERVICE" \
  --region="$REGION" \
  --update-env-vars="VIX_ENABLE_DOWNLOADS=1"
```

---

## Option 2: GitHub Actions Auto-Deploy (Recommended)

इस repo में दो workflows पहले से जोड़ दिए गए हैं:
- `.github/workflows/ci.yml` — हर push/PR पर tests और Docker build check करता है।
- `.github/workflows/deploy-cloud-run.yml` — `main` पर push होते ही (या Actions tab से manual button दबाने पर) Google Cloud Run पर deploy करता है।

### एक बार का setup (Google Cloud Shell में चलाएँ):

```bash
export PROJECT_ID="YOUR_PROJECT_ID"
export REGION="asia-south1"
export SERVICE="vixrola-backend"
export REPO="Vixrola/vixrola-backend"
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")

gcloud config set project "$PROJECT_ID"
gcloud services enable iamcredentials.googleapis.com run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

# Service account बनाएँ
gcloud iam service-accounts create github-deployer --display-name="GitHub Actions Cloud Run Deployer"
export SA="github-deployer@${PROJECT_ID}.iam.gserviceaccount.com"

# ज़रूरी permissions दें
for ROLE in roles/run.admin roles/cloudbuild.builds.editor roles/artifactregistry.writer roles/iam.serviceAccountUser roles/storage.admin; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${SA}" \
    --role="$ROLE"
done

# Workload Identity Pool & Provider बनाएँ (कोई JSON key की ज़रूरत नहीं)
gcloud iam workload-identity-pools create "github-pool" --location="global" --display-name="GitHub Pool"
gcloud iam workload-identity-pools providers create-oidc "github-provider" \
  --location="global" \
  --workload-identity-pool="github-pool" \
  --display-name="GitHub Provider" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository=='${REPO}'" \
  --issuer-uri="https://token.actions.githubusercontent.com"

# GitHub repo को Service Account use करने की permission दें
gcloud iam service-accounts add-iam-policy-binding "$SA" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github-pool/attribute.repository/${REPO}"

# ये values GitHub Repository Variables में डालनी हैं:
echo "GCP_PROJECT_ID=${PROJECT_ID}"
echo "GCP_REGION=${REGION}"
echo "CLOUD_RUN_SERVICE=${SERVICE}"
echo "GCP_SERVICE_ACCOUNT=${SA}"
echo "GCP_WORKLOAD_IDENTITY_PROVIDER=projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github-pool/providers/github-provider"
```

### GitHub में Variables सेट करें:
1. `Vixrola/vixrola-backend` → **Settings** → **Secrets and variables** → **Actions** → **Variables** tab।
2. ऊपर print हुई 5 variables add करें:
   - `GCP_PROJECT_ID`
   - `GCP_REGION` (`asia-south1`)
   - `CLOUD_RUN_SERVICE` (`vixrola-backend`)
   - `GCP_SERVICE_ACCOUNT`
   - `GCP_WORKLOAD_IDENTITY_PROVIDER`
3. Optional variables:
   - `VIX_ENABLE_DOWNLOADS`: `0` (default) या `1`
   - `CLOUD_RUN_ALLOW_UNAUTHENTICATED`: `false` (default) या `true`

इसके बाद **Actions** tab → **Deploy to Google Cloud Run** → **Run workflow** से कभी भी deploy कर सकते हैं!

---

## Frontend (`vixrola.com`) को Backend से जोड़ना

Deploy होने के बाद Cloud Run आपको एक HTTPS URL देगा (जैसे `https://vixrola-backend-xxxx.a.run.app`):
1. Health check खोलकर verify करें:
   `https://<your-cloud-run-url>/api/health`
2. Hostinger/frontend के `<body data-api-base="https://<your-cloud-run-url>">` में वह URL सेट करें।
3. `app.py` में `https://vixrola.com` और `https://www.vixrola.com` पहले से CORS में allowed हैं।

---

## Important Safety Notes
- Prototype memory storage और rate limit के कारण `--max-instances=1` और `--min-instances=0` रखें।
- YouTube/YTDL supported नहीं है (केवल Instagram, Facebook, TikTok, X/Twitter, Pinterest)।
- Public launch से पहले `README.md` में दिए गए Cloud Run deployment gate (budget alert, outbound network restriction, rate limiting) जरूर चेक करें।
