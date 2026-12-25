#!/bin/sh
# Local throwaway database for the repeated-run test. Listens on this machine only.
HERE=${REPEAT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)/work/03}
setsid nohup mariadbd --user=mysql --datadir="$HERE/mysql" --socket=/tmp/deep-mysql.sock --port=33306 --pid-file=/tmp/deep-mysql.pid --bind-address=127.0.0.1 --innodb-buffer-pool-size=256M --max-allowed-packet=64M > "$HERE/mysql.log" 2>&1 &
