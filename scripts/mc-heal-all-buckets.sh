#!/bin/bash
#
# Heal all buckets of an mc alias sequentially (mc admin heal --scan=deep --remove).
#
# Examples:
#   nohup bash mc-heal-all-buckets.sh > /dev/null 2>&1 &
#   disown
#
#   nohup bash mc-heal-all-buckets.sh -a site1 -l mc-heal-run1.log -d /tmp/mc-heal-all-buckets \
#     > /dev/null 2>&1 &
#   disown
#
#   # Resume a previous run, skipping buckets already healed:
#   nohup bash mc-heal-all-buckets.sh -a site1 -l mc-heal-run1.log -d /tmp/mc-heal-all-buckets -r \
#     > /dev/null 2>&1 &
#   disown
#
# Resulting layout (-l mc-heal-run1.log -d /tmp/mc-heal-all-buckets):
#   /tmp/mc-heal-all-buckets/
#     mc-heal-run1.log                <- overall summary (start/end/skip per bucket)
#     mc-heal-run1-bucket-a.log       <- full mc admin heal output for bucket-a
#     mc-heal-run1-bucket-b.log
#     ...
#
set -euo pipefail

ALIAS=site1
LOGFILE=mc-heal-run1.log
LOGDIR=/tmp/mc-heal-all-buckets
RESUME=0
VERBOSE=0

usage() {
  echo "Usage: $0 [-a alias] [-l logfile.log] [-d logdir] [-r] [-v]" >&2
  echo "  -a  mc alias (default: site1)" >&2
  echo "  -l  summary log file name, must end in .log (default: mc-heal-run1.log)" >&2
  echo "  -d  log directory (default: /tmp/mc-heal-all-buckets)" >&2
  echo "  -r  resume: skip buckets whose log already contains END HEALING" >&2
  echo "  -v  verbose: keep 'Green -> Green' lines in the bucket logs" >&2
  exit 1
}

while getopts "a:l:d:rvh" opt; do
  case "$opt" in
    a) ALIAS="$OPTARG" ;;
    l) LOGFILE="$OPTARG" ;;
    d) LOGDIR="$OPTARG" ;;
    r) RESUME=1 ;;
    v) VERBOSE=1 ;;
    h) usage ;;
    *) usage ;;
  esac
done

[[ "$LOGFILE" == *.log ]] || { echo "-l must end in .log" >&2; exit 1; }

PREFIX="${LOGFILE%.log}"
SUMMARY="$LOGDIR/$LOGFILE"

if [[ "$RESUME" -eq 0 && -d "$LOGDIR" ]] && find "$LOGDIR" -maxdepth 1 -name "${PREFIX}-*.log" -print -quit | grep -q .; then
  echo "Logs already exist in $LOGDIR for $PREFIX (use -r to resume)." >&2
  echo "To clean up: rm -f \"$SUMMARY\" \"$LOGDIR/${PREFIX}\"-*.log" >&2
  exit 1
fi

mkdir -p "$LOGDIR"

for b in $(mc ls "$ALIAS" | grep '0B' | awk '{print $NF}' | grep '/$'); do
  bucket="${b%/}"
  bucketlog="$LOGDIR/${PREFIX}-${bucket}.log"

  if [[ "$RESUME" -eq 1 && -f "$bucketlog" ]] && grep -q "END HEALING" "$bucketlog"; then
    echo "=== $(date '+%F %T') SKIP $bucket (already healed) ===" | tee -a "$SUMMARY"
    continue
  fi

  echo "=== $(date '+%F %T') START HEALING $bucket -> $bucketlog ===" | tee -a "$SUMMARY" "$bucketlog"
  if [[ "$VERBOSE" -eq 1 ]]; then
    mc admin heal -r --scan=deep --remove "$ALIAS/$bucket" >> "$bucketlog" 2>&1
  else
    mc admin heal -r --scan=deep --remove "$ALIAS/$bucket" 2>&1 \
      | grep -v "Green  ->  Green" >> "$bucketlog"
  fi
  tail -n 2 "$bucketlog" | tee -a "$SUMMARY"
  echo "=== $(date '+%F %T') END HEALING $bucket ===" | tee -a "$SUMMARY" "$bucketlog"
done
