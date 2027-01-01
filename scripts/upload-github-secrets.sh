#!/bin/sh
set -eu

env_name="${1:-weightsync}"
output=$(uv run --locked weightsync config --print)

printf '%s\n' "$output" | while IFS='=' read -r key value; do
  case "$key" in
    ""|"#"*|withings.callback_url|withings.access_token|withings.user_id) continue ;;
  esac
  secret_name=$(printf '%s' "$key" | tr '[:lower:].' '[:upper:]_')
  printf '%s' "$value" | gh secret set "$secret_name" --env "$env_name"
  printf 'set %s\n' "$secret_name"
done

secret_list=$(gh secret list --env "$env_name")
if ! printf '%s\n' "$secret_list" | grep -q '^GH_SECRET_TOKEN[[:space:]]'; then
  "$(dirname "$0")/setup-github-token.sh" "$env_name"
fi
