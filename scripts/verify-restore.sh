#!/usr/bin/env bash
# Compare a restored database with its source after a restore drill.
#   SOURCE_DSN=postgresql://travelnet_backup:...@host/travelnet \
#   TARGET_DSN=postgresql://travelnet_backup:...@host/travelnet_restore scripts/verify-restore.sh
# Both DSNs should use a role that bypasses RLS (the backup role) so every row is counted.
# Checks: same Alembic revision, same row count in every table, ledger balanced, and RLS
# still forced on the restored tables. Exits non-zero on any difference.
set -euo pipefail
: "${SOURCE_DSN:?}" "${TARGET_DSN:?}"
q() { psql -X -A -t -q --dbname="$1" -c "$2"; }
counts() {
  q "$1" "SELECT string_agg(format('%s=%s', relname, n), ' ' ORDER BY relname) FROM (
    SELECT c.relname, (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I', c.relname), false, true, '')))[1]::text::bigint AS n
    FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace
    WHERE s.nspname = 'public' AND c.relkind = 'r') t"
}
fail=0
src_rev=$(q "$SOURCE_DSN" "SELECT version_num FROM alembic_version")
dst_rev=$(q "$TARGET_DSN" "SELECT version_num FROM alembic_version")
echo "revision: source=$src_rev restored=$dst_rev"
[ "$src_rev" = "$dst_rev" ] || fail=1
src=$(counts "$SOURCE_DSN"); dst=$(counts "$TARGET_DSN")
if [ "$src" = "$dst" ]; then
  echo "row counts: identical ($(echo "$src" | wc -w) tables)"
else
  echo "row counts differ:"; diff <(tr ' ' '\n' <<<"$src") <(tr ' ' '\n' <<<"$dst") || true; fail=1
fi
bal=$(q "$TARGET_DSN" "SELECT coalesce(sum(debit),0) = coalesce(sum(credit),0) FROM journal_lines")
echo "ledger balanced: $bal"; [ "$bal" = "t" ] || fail=1
unforced=$(q "$TARGET_DSN" "SELECT count(*) FROM pg_class c JOIN pg_namespace s ON s.oid=c.relnamespace
  WHERE s.nspname='public' AND c.relkind='r' AND c.relrowsecurity AND NOT c.relforcerowsecurity")
echo "tables with RLS not forced: $unforced"; [ "$unforced" = "0" ] || fail=1
[ "$fail" = 0 ] && echo "RESTORE VERIFIED" || { echo "RESTORE CHECK FAILED"; exit 1; }
