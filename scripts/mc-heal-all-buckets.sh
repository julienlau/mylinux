#!/bin/bash
set -euo pipefail

ALIAS=site1
LOGFILE=/tmp/heal-all-summary.log

usage() {
  echo "Usage: $0 [-a alias] [-l logfile]" >&2
  echo "  -a  alias mc (defaut: site1)" >&2
  echo "  -l  fichier de log resume (defaut: /tmp/heal-all-summary.log)" >&2
  exit 1
}

while getopts "a:l:h" opt; do
  case "$opt" in
    a) ALIAS="$OPTARG" ;;
    l) LOGFILE="$OPTARG" ;;
    h) usage ;;
    *) usage ;;
  esac
done

LOGDIR="${LOGFILE%.*}-logs"
mkdir -p "$LOGDIR"

for b in $(mc ls "$ALIAS" | grep '0B' | awk '{print $NF}' | grep '/$'); do
  bucket="${b%/}"
  echo "=== $(date '+%F %T') START $bucket ==="
  mc admin heal -r --scan=deep --remove "$ALIAS/$bucket" 2>&1 \
    | grep -v "Green  ->  Green" >> "$LOGDIR/$bucket.log"
  echo "=== $(date '+%F %T') END $bucket ==="
done
