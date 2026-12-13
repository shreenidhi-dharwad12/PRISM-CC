#!/usr/bin/env bash
# One-time cluster bootstrap, run on the control node through SSM Session Manager
# after `terraform apply` (the nodes have already joined k3s through user-data):
#   sudo bash deploy/bootstrap.sh <terraform-output-json>
# It creates the prism-secrets Secret from SSM Parameter Store and hands over to Argo CD.
set -euo pipefail
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
OUT=${1:?usage: bootstrap.sh terraform-outputs.json}
REGION=$(jq -r .region.value "$OUT")
PREFIX=$(jq -r .ssm_prefix.value "$OUT")
BUCKET=$(jq -r .bucket_name.value "$OUT")
DB_HOST=$(jq -r .db_endpoint.value "$OUT")

param() { aws ssm get-parameter --region "$REGION" --with-decryption --name "$PREFIX/$1" --query Parameter.Value --output text; }

kubectl apply -f "$(dirname "$0")/k8s/00-namespaces.yaml"
# The RDS parameter group forces TLS (rds.force_ssl=1); sslmode=require encrypts the connection.
kubectl -n prism-system create secret generic prism-secrets \
  --from-literal=PRISM_DATABASE_URL="postgresql+psycopg://prism:$(param db_password)@${DB_HOST}:5432/prism?sslmode=require" \
  --from-literal=PRISM_S3_BUCKET="$BUCKET" \
  --from-literal=PRISM_JWT_SECRET="$(param jwt_secret)" \
  --from-literal=PRISM_ADMIN_EMAIL="$(param admin_email)" \
  --from-literal=PRISM_ADMIN_PASSWORD="$(param admin_password)" \
  --dry-run=client -o yaml | kubectl apply -f -

# Argo CD, then the root application (everything else is GitOps from here)
kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n argocd --server-side -f https://raw.githubusercontent.com/argoproj/argo-cd/v2.13.2/manifests/install.yaml
kubectl -n argocd patch deploy argocd-server --type merge -p '{"spec":{"template":{"spec":{"nodeSelector":{"prism.lab/role":"control"},"tolerations":[{"key":"prism.lab/control","operator":"Exists","effect":"NoSchedule"}]}}}}' || true
kubectl apply -f "$(dirname "$0")/argocd/root.yaml"
echo "Argo CD is syncing. Watch with: kubectl -n argocd get applications -w"
