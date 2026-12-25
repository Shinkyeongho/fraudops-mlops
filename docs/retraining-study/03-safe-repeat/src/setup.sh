#!/bin/sh
# Prepares topic 3 once: a changed and an unchanged copy of the project code, and an empty throwaway database.
# Needs root and mariadb-server. The passwords are for this local database only.
set -e
SRC=$(cd "$(dirname "$0")" && pwd)
WORK=$(cd "$SRC/../.." && pwd)/work
HERE=${REPEAT_DIR:-$WORK/03}
CODE=${FRAUDOPS_REPO:-$WORK/repo}
[ -e "$HERE/mysql" ] && { echo "$HERE/mysql already exists"; exit 1; }

mkdir -p "$HERE/run" "$HERE/original" "$HERE/repo" "$HERE/mysql"
cp -r "$CODE/airflow" "$HERE/original/"
cp -r "$CODE/airflow" "$CODE/backend" "$CODE/database" "$CODE/ml" "$CODE/tests" "$HERE/repo/"
cp "$SRC"/dags/*.py "$HERE/repo/airflow/dags/"
cp "$SRC"/database/*.sql "$HERE/repo/database/"
cp "$SRC"/tests/*.py "$HERE/repo/tests/"

chown mysql "$HERE/mysql"
mariadb-install-db --user=mysql --datadir="$HERE/mysql" --skip-test-db > "$HERE/mysql-install.log" 2>&1
REPEAT_DIR="$HERE" sh "$SRC/start_db.sh"
DB="mariadb --socket=/tmp/deep-mysql.sock"
for _ in $(seq 60); do $DB -e 'SELECT 1' > /dev/null 2>&1 && break; sleep .5; done
$DB -e 'CREATE DATABASE fraudops CHARACTER SET utf8mb4'
for file in 003_service_schema_draft 015_score_policies 016_retraining_history_windows; do
    $DB --default-character-set=utf8mb4 fraudops < "$HERE/repo/database/$file.sql"
done
$DB -e "CREATE USER reader IDENTIFIED BY 'local-only'; GRANT SELECT ON fraudops.* TO reader;
        CREATE USER history IDENTIFIED BY 'local-only'; GRANT SELECT, INSERT, UPDATE ON fraudops.retraining_history TO history"
echo "ready: $HERE"
