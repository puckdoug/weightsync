#!/bin/sh
set -eu

env_name="${1:-weightsync}"

if [ -t 0 ]; then
  cat >&2 <<EOF
Stores GH_SECRET_TOKEN in GitHub environment '${env_name}'.
Paste your fine-grained GitHub Personal Access Token (starts with github_pat_).

If you don't have one yet:
  1. Open https://github.com/settings/personal-access-tokens/new
  2. Repository access: Only select repositories -> puckdoug/weightsync
  3. Repository permissions: Environments -> Read and write
  4. Generate token, copy it, and paste it below (input is hidden).

EOF
fi

exec gh secret set GH_SECRET_TOKEN --env "$env_name"
