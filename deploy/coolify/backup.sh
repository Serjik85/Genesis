#!/bin/sh
# Run inside the DB container under an operator-controlled schedule. No retention deletion.
set -eu
umask 077
fail() { printf '%s\n' "$1" >&2; exit 1; }
target=${GENESIS_BACKUP_DATABASE:?Explicit backup database required; no default is selected}
expected=${GENESIS_BACKUP_EXPECTED_DATABASE:?Independent expected database required}
user=${POSTGRES_USER:?Explicit database user required}
host=${GENESIS_BACKUP_HOST:-/var/run/postgresql}
port=${GENESIS_BACKUP_PORT:-5432}
# Shared env_file/libpq defaults must not redirect this local-container backup.
unset PGSERVICE PGSERVICEFILE PGDATABASE PGHOSTADDR PGOPTIONS
case "$host" in *,*) fail 'Multiple backup hosts are not supported';; esac
case "$port" in ''|*[!0-9]*) fail 'Invalid backup port';; esac
# --dbname also accepts connection strings. This adapter accepts literal names only.
case "$target" in ''|*[!A-Za-z0-9_-]*) fail 'Invalid literal backup database name';; esac
[ "$target" = "$expected" ] || fail 'Backup target differs from the expected database'
actual=$(psql -X --no-password --host="$host" --port="$port" --username="$user" --dbname="$target" --tuples-only --no-align \
  --set=ON_ERROR_STOP=on --command='SELECT current_database()' 2>/dev/null) \
  || fail 'Backup target verification failed; no dump created'
[ "$actual" = "$expected" ] || fail 'Connected database differs from the expected database'
directory=${GENESIS_BACKUP_DIRECTORY:-/backups}
work=$(mktemp "$directory/world-$target-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX.partial")
trap 'rm -f -- "$work"' EXIT HUP INT TERM
pg_dump --no-password --host="$host" --port="$port" --username="$user" --dbname="$target" --format=custom --file="$work" 2>/dev/null \
  || fail 'Database dump failed; incomplete dump discarded'
pg_restore --list "$work" >/dev/null 2>&1 || fail 'Dump integrity check failed; incomplete dump discarded'
final="${work%.partial}.dump"
test ! -e "$final"
mv -- "$work" "$final"
sha256sum "$final" >"$final.sha256"
printf '%s\n' 'Local full database backup completed; encrypted off-host copy and restore test still required.'
