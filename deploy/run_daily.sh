#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${OPTIBOT_ROOT:-/opt/neon-core-244}"
LOG_DIR="${OPTIBOT_LOG_DIR:-/srv/optibot-logs}"
IMAGE="${OPTIBOT_IMAGE:-neon-core-244}"
BUCKET="${OCI_LOG_BUCKET:?OCI_LOG_BUCKET is required}"
AUTH="${OCI_AUTH:-instance_principal}"

mkdir -p "$LOG_DIR"
cd "$ROOT_DIR"

set +e
docker run --rm \
  --env-file "$ROOT_DIR/.env" \
  -v "$ROOT_DIR/articles:/app/articles" \
  -v "$LOG_DIR:/app/logs" \
  "$IMAGE"
status=$?
set -e

upload_object() {
  local file="$1"
  local object_name="$2"
  local content_type="$3"
  if [[ -f "$LOG_DIR/$file" ]]; then
    oci os object put \
      --auth "$AUTH" \
      --bucket-name "$BUCKET" \
      --file "$LOG_DIR/$file" \
      --name "$object_name" \
      --content-type "$content_type" \
      --force >/dev/null
  fi
}

upload_object "latest.log" "latest.log" "text/plain"
upload_object "history.log" "history.log" "text/plain"

exit "$status"
