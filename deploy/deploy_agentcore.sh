#!/usr/bin/env bash
# Deploy monk-ticket-triage to AWS Bedrock AgentCore (lean direct_code_deploy).
set -euo pipefail

export AGENTCORE_SUPPRESS_RECOMMENDATION=1

NAME="${AGENT_NAME:-monk_ticket_triage}"
ENTRYPOINT="${ENTRYPOINT:-deploy/agentcore_entrypoint.py}"
REGION="${AWS_REGION:-us-east-1}"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
elif [[ -f ../starter-repo/.env ]]; then
  set -a
  # shellcheck disable=SC1091
  source ../starter-repo/.env
  set +a
fi

# Wipe cached dependency zips so lean requirements actually take effect.
rm -rf .bedrock_agentcore

echo "Configuring $NAME (region=$REGION, entrypoint=$ENTRYPOINT)"

agentcore configure \
  --name "$NAME" \
  --entrypoint "$ENTRYPOINT" \
  --runtime PYTHON_3_11 \
  --deployment-type direct_code_deploy \
  --idle-timeout 600 \
  --region "$REGION" \
  --requirements-file requirements-agentcore.txt \
  --non-interactive

echo "Launching $NAME..."
agentcore launch --agent "$NAME" --auto-update-on-conflict --force-rebuild-deps

echo "Done. Tail logs with: agentcore logs $NAME --follow"
