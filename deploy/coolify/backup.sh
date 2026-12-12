#!/bin/sh
# Run inside the DB container under an operator-controlled schedule. No retention deletion.
set -eu
umask 077
work=$(mktemp "/backups/world-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX.partial")
trap 'rm -f -- "$work"' EXIT HUP INT TERM
pg_dump --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" --format=custom --file="$work"
pg_restore --list "$work" >/dev/null
final="${work%.partial}.dump"
test ! -e "$final"
mv -- "$work" "$final"
sha256sum "$final" >"$final.sha256"
printf '%s\n' 'Local full database backup completed; encrypted off-host copy and restore test still required.'
