#!/usr/bin/env bash
# Encrypted PostgreSQL backup.
#   BACKUP_KEY_FILE=/secure/backup.key DATABASE_DSN=postgresql://... scripts/backup.sh [out_dir]
# Produces <out_dir>/travelnet-<UTC timestamp>.dump.enc and a .sha256 checksum.
# Encryption: AES-256-CBC with PBKDF2 (600k iterations) via openssl; the key file must be
# stored separately from the backups (e.g. in the secret manager).
set -euo pipefail
: "${DATABASE_DSN:?DATABASE_DSN is required (backup role with BYPASSRLS, e.g. postgresql://travelnet_backup:...@host/travelnet)}"
: "${BACKUP_KEY_FILE:?BACKUP_KEY_FILE is required}"
OUT_DIR="${1:-./backups}"
mkdir -p "$OUT_DIR"
umask 077
TS="$(date -u +%Y%m%dT%H%M%SZ)"
FILE="$OUT_DIR/travelnet-$TS.dump.enc"
pg_dump --format=custom --no-owner --dbname="$DATABASE_DSN" \
  | openssl enc -aes-256-cbc -salt -pbkdf2 -iter 600000 -pass "file:$BACKUP_KEY_FILE" -out "$FILE"
sha256sum "$FILE" > "$FILE.sha256"
echo "$FILE"
