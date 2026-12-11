#!/bin/sh
# Runs on the EC2 instance: deploy.sh <image-tag>
set -eu
cd /opt/bugtracker
. ./instance.env # AWS_REGION, REPOSITORY, LOG_GROUP, SITE_ADDRESS, PARAMETER_PREFIX, SECURE
TAG="${1:?usage: deploy.sh <image-tag>}"

param() {
  aws ssm get-parameter --region "$AWS_REGION" --with-decryption \
    --name "$PARAMETER_PREFIX/$1" --query Parameter.Value --output text
}

umask 077
cat > app.env <<EOF
APP_ENV=production
SECRET_KEY=$(param SECRET_KEY)
JWT_SECRET=$(param JWT_SECRET)
DATABASE_URL=$(param DATABASE_URL)
TRUSTED_PROXIES=1
SESSION_COOKIE_SECURE=$SECURE
ALLOW_REGISTRATION=false
EOF

export IMAGE="$REPOSITORY:$TAG" AWS_REGION LOG_GROUP SITE_ADDRESS
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "${REPOSITORY%%/*}"
docker compose -f compose.prod.yml pull
docker compose -f compose.prod.yml up -d --wait --wait-timeout 300
docker image prune -f
