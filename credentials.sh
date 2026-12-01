#!/bin/bash
PROJECT_ID="qimen-billing"
SERVICE_ACCOUNT_NAME="revenuecat-service-account"
KEY_FILE_NAME="revenuecat-key"

set -e

gcloud config set project "$PROJECT_ID"

echo "Enabling APIs..."
gcloud services enable cloudresourcemanager.googleapis.com iam.googleapis.com
gcloud services enable androidpublisher.googleapis.com playdeveloperreporting.googleapis.com pubsub.googleapis.com

SA_EMAIL="$SERVICE_ACCOUNT_NAME@$PROJECT_ID.iam.gserviceaccount.com"

echo "Creating service account (if needed)..."
if gcloud iam service-accounts describe "$SA_EMAIL" >/dev/null 2>&1; then
  echo "Service account already exists, skipping creation"
else
  gcloud iam service-accounts create "$SERVICE_ACCOUNT_NAME" \
    --description="Service account for RevenueCat integration" \
    --display-name="RevenueCat Service Account"
  echo "Waiting 30s for service account to propagate..."
  sleep 30
fi

echo "Granting roles..."
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$SA_EMAIL" --role="roles/pubsub.editor" --quiet
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$SA_EMAIL" --role="roles/monitoring.viewer" --quiet

echo "Generating JSON key..."
rm -f "$KEY_FILE_NAME.json"
gcloud iam service-accounts keys create "$KEY_FILE_NAME.json" \
  --iam-account="$SA_EMAIL" --quiet

echo "========================================"
echo "SUCCESS"
echo "Service account: $SA_EMAIL"
echo "Key file:"
ls -l "$KEY_FILE_NAME.json"
echo "========================================"
