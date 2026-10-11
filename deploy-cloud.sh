#!/usr/bin/env bash
# Puts NusaCarbon online on Google Cloud Run (Jakarta region), in the same Google Cloud project as Earth Engine.
# Your laptop then only needs a browser.
#
# Before the first run:
#   1. Install the Google Cloud CLI:  https://cloud.google.com/sdk/docs/install   then:  gcloud auth login
#   2. The project needs a billing account (Cloud Run's free tier covers light use; you are only charged above it).
#   3. Move the database to the cloud first:  bash cloud-db.sh "postgresql://..."   (Supabase). A container's disk is
#      wiped on every restart, so the app refuses to deploy with the local SQLite file.
#
#   bash deploy-cloud.sh            deploy (or update) the app
#   bash deploy-cloud.sh --ml       also include the CNN (PyTorch CPU); copy trained weights into backend/ml/models first
set -euo pipefail
cd "$(dirname "$0")"
set -a; [ -f .env ] && . ./.env; set +a
PROJECT=${EE_PROJECT:-lyrical-respect-510101-d5}
REGION=${REGION:-asia-southeast2}          # Jakarta
SERVICE=${SERVICE:-nusacarbon}
SA="nusacarbon-run@${PROJECT}.iam.gserviceaccount.com"

command -v gcloud >/dev/null || { echo "Install the Google Cloud CLI first: https://cloud.google.com/sdk/docs/install"; exit 1; }
if [ -z "${DATABASE_URL:-}" ]; then
  echo "DATABASE_URL is empty: your data is still in the local SQLite file."
  echo "Run  bash cloud-db.sh \"postgresql://...\"  first (it copies everything to Supabase and fills in .env)."; exit 1
fi
# the Dockerfile builds the web app itself

echo "== Project $PROJECT · region $REGION · service $SERVICE"
gcloud config set project "$PROJECT" >/dev/null
echo "== 1/5 Enabling Cloud Run, Cloud Build, Artifact Registry, Secret Manager, Earth Engine"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com earthengine.googleapis.com >/dev/null

echo "== 2/5 Service account for the app (Earth Engine access)"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create nusacarbon-run --display-name "NusaCarbon Cloud Run" >/dev/null
for ROLE in roles/earthengine.writer roles/serviceusage.serviceUsageConsumer roles/secretmanager.secretAccessor; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$SA" --role "$ROLE" --condition=None >/dev/null
done

echo "== 3/5 Storing secrets in Secret Manager (never in the image)"
put_secret() {  # name value
  if gcloud secrets describe "$1" >/dev/null 2>&1; then printf '%s' "$2" | gcloud secrets versions add "$1" --data-file=- >/dev/null
  else printf '%s' "$2" | gcloud secrets create "$1" --data-file=- --replication-policy=automatic >/dev/null; fi
}
put_secret nusacarbon-database-url "$DATABASE_URL"
SECRETS="DATABASE_URL=nusacarbon-database-url:latest"
if [ -n "${GOOGLE_CLIENT_SECRET:-}" ]; then
  put_secret nusacarbon-google-secret "$GOOGLE_CLIENT_SECRET"
  SECRETS="$SECRETS,GOOGLE_CLIENT_SECRET=nusacarbon-google-secret:latest"
fi

echo "== 4/5 Building and deploying (first time takes ~5-8 minutes)"
EXTRA=(); MEM=1Gi
if [ "${1:-}" = "--ml" ]; then EXTRA=(--set-build-env-vars WITH_ML=1); MEM=2Gi; fi
URL_GUESS=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)' 2>/dev/null || true)
ENVV="EE_PROJECT=$PROJECT,NC_WARM=1"
[ -n "${GOOGLE_CLIENT_ID:-}" ] && ENVV="$ENVV,GOOGLE_CLIENT_ID=$GOOGLE_CLIENT_ID"
[ -n "${GOOGLE_ALLOWED_DOMAINS:-}" ] && ENVV="$ENVV,GOOGLE_ALLOWED_DOMAINS=$GOOGLE_ALLOWED_DOMAINS"
[ -n "$URL_GUESS" ] && ENVV="$ENVV,GOOGLE_REDIRECT_URI=$URL_GUESS/api/auth/google/callback"
gcloud run deploy "$SERVICE" --source . --region "$REGION" --service-account "$SA" \
  --set-secrets "$SECRETS" --set-env-vars "$ENVV" "${EXTRA[@]}" \
  --memory "$MEM" --cpu 1 --timeout 900 --concurrency 20 --min-instances 0 --max-instances 3 \
  --allow-unauthenticated --quiet

URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')
echo "== 5/5 Checking $URL"
sleep 3; curl -fsS "$URL/api/health" | head -c 400 || true
echo
echo "NusaCarbon is online: $URL"
echo "Sign in with your existing account (the data is in Supabase)."
if [ -n "${GOOGLE_CLIENT_ID:-}" ]; then
  echo "Google sign-in: add  $URL/api/auth/google/callback  as an authorised redirect URI in the Google Cloud console,"
  echo "then run this script once more so the app picks it up."
fi
