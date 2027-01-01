#!/bin/sh
set -eu

days="7"
destinations=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --days)
      if [ "$#" -lt 2 ]; then
        printf '--days requires a value\n' >&2
        exit 2
      fi
      days="$2"
      shift 2
      ;;
    --days=*)
      days="${1#--days=}"
      shift
      ;;
    [0-9]*)
      days="$1"
      shift
      ;;
    *)
      if [ -n "$destinations" ]; then
        destinations="$destinations $1"
      else
        destinations="$1"
      fi
      shift
      ;;
  esac
done

case "$days" in
  ''|*[!0-9]*|0*)
    printf 'days must be a positive integer\n' >&2
    exit 2
    ;;
esac

if [ -z "$destinations" ]; then
  destinations="screen"
elif [ "$destinations" = "all" ]; then
  destinations=""
fi

prev_id=$(gh run list --workflow sync.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId // ""')

if [ -n "$destinations" ]; then
  gh workflow run sync.yml --ref main -f "destinations=$destinations" -f "days=$days"
else
  gh workflow run sync.yml --ref main -f "days=$days"
fi

run_id=""
attempts=0
while [ "$attempts" -lt 15 ]; do
  latest_id=$(gh run list --workflow sync.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId // ""')
  if [ -n "$latest_id" ] && [ "$latest_id" != "$prev_id" ]; then
    run_id="$latest_id"
    break
  fi
  attempts=$((attempts + 1))
  sleep 2
done

if [ -z "$run_id" ]; then
  printf 'Workflow triggered, but new run ID was not found yet. Check: gh run list --workflow sync.yml\n' >&2
  exit 1
fi

exec gh run watch "$run_id" --exit-status
