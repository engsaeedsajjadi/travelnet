#!/usr/bin/env bash
# Restore an encrypted backup into an EMPTY target database (never run against production
# without an approved change request).
#   BACKUP_KEY_FILE=/secure/backup.key TARGET_DSN=postgresql://... scripts/restore.sh file.dump.enc
set -euo pipefail
FILE="${1:?usage: restore.sh <file.dump.enc>}"
: "${TARGET_DSN:?TARGET_DSN is required}"
: "${BACKUP_KEY_FILE:?BACKUP_KEY_FILE is required}"
sha256sum -c "$FILE.sha256"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass "file:$BACKUP_KEY_FILE" -in "$FILE" \
  | pg_restore --no-owner --role=travelnet_owner --exit-on-error --dbname="$TARGET_DSN"
echo "restored $FILE"
