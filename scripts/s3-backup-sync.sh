#!/usr/bin/env bash
set -uo pipefail

SOURCE_DIR="${1:-}"
DESTINATION="${2:-}"
AWS_REGION="${AWS_REGION:-ap-south-1}"
LOG_DIR="${LOG_DIR:-./logs}"

SCANNED=0
SKIPPED=0
UPLOADED=0
FAILED=0

mkdir -p "$LOG_DIR"
TIMESTAMP=$(date -u '+%Y%m%d-%H%M%S')
LOG_FILE="$LOG_DIR/s3-backup-$TIMESTAMP.log"

log() {
  echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*" | tee -a "$LOG_FILE"
}

if [[ -z "$SOURCE_DIR" || -z "$DESTINATION" ]]; then
  echo "Usage: $0 <local-directory> <s3://bucket/prefix>"
  exit 2
fi

if [[ ! -d "$SOURCE_DIR" || "$DESTINATION" != s3://* ]]; then
  echo "ERROR: Invalid source directory or S3 destination"
  exit 2
fi

for cmd in aws sha256sum find stat; do
  command -v "$cmd" >/dev/null 2>&1 || {
    echo "ERROR: Missing command: $cmd"
    exit 2
  }
done

SOURCE_DIR="$(cd "$SOURCE_DIR" && pwd)"
S3_PATH="${DESTINATION#s3://}"
BUCKET="${S3_PATH%%/*}"
PREFIX=""

if [[ "$S3_PATH" == */* ]]; then
  PREFIX="${S3_PATH#*/}"
fi

PREFIX="${PREFIX%/}"

log "Starting backup: source=$SOURCE_DIR destination=$DESTINATION"

while IFS= read -r -d '' FILE; do
  ((SCANNED+=1))

  RELATIVE_PATH="${FILE#"$SOURCE_DIR"/}"

  if [[ -n "$PREFIX" ]]; then
    S3_KEY="$PREFIX/$RELATIVE_PATH"
  else
    S3_KEY="$RELATIVE_PATH"
  fi

  LOCAL_SIZE=$(stat -c '%s' "$FILE")
  LOCAL_SHA=$(sha256sum "$FILE" | awk '{print $1}')

  if REMOTE_SIZE=$(aws s3api head-object \
      --bucket "$BUCKET" \
      --key "$S3_KEY" \
      --region "$AWS_REGION" \
      --query ContentLength \
      --output text 2>/dev/null); then

    REMOTE_SHA=$(aws s3api head-object \
      --bucket "$BUCKET" \
      --key "$S3_KEY" \
      --region "$AWS_REGION" \
      --query 'Metadata.sha256' \
      --output text 2>/dev/null || echo "None")

    if [[ "$REMOTE_SIZE" == "$LOCAL_SIZE" ]]; then
      if [[ "$REMOTE_SHA" == "$LOCAL_SHA" || "$REMOTE_SHA" == "None" ]]; then
        ((SKIPPED+=1))
        log "SKIPPED: $RELATIVE_PATH"
        continue
      fi
    fi
  fi

  UPLOAD_ARGS=(
    s3 cp "$FILE" "s3://$BUCKET/$S3_KEY"
    --region "$AWS_REGION"
    --metadata "sha256=$LOCAL_SHA"
  )

  if [[ -n "${KMS_KEY_ID:-}" ]]; then
    UPLOAD_ARGS+=(--sse aws:kms --sse-kms-key-id "$KMS_KEY_ID")
  fi

  if aws "${UPLOAD_ARGS[@]}" >> "$LOG_FILE" 2>&1; then
    ((UPLOADED+=1))
    log "UPLOADED: $RELATIVE_PATH"
  else
    ((FAILED+=1))
    log "FAILED: $RELATIVE_PATH"
  fi

done < <(find "$SOURCE_DIR" -type f -print0)

log "SUMMARY: scanned=$SCANNED skipped=$SKIPPED uploaded=$UPLOADED failed=$FAILED"

if [[ -n "${SLACK_WEBHOOK_URL:-}" ]]; then
  MESSAGE="S3 backup: scanned=$SCANNED skipped=$SKIPPED uploaded=$UPLOADED failed=$FAILED"
  curl -fsS -X POST -H 'Content-Type: application/json' \
    --data "$(python3 -c 'import json,sys; print(json.dumps({"text":sys.argv[1]}))' "$MESSAGE")" \
    "$SLACK_WEBHOOK_URL" >/dev/null || log "WARNING: Slack notification failed"
fi

[[ "$FAILED" -eq 0 ]]
