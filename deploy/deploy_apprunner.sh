#!/usr/bin/env bash
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
SERVICE="monk-ticket-triage-ui"
REPOSITORY="monk-ticket-triage-ui"
AUTOSCALING="monk-ticket-triage-single"
ACCESS_ROLE="AppRunnerECRAccessRole-monk-ticket-triage"
INSTANCE_ROLE="AppRunnerInstanceRole-monk-ticket-triage"
PASSWORD_FILE=".apprunner-password"
AGENTCORE_RUNTIME_ARN="${AGENTCORE_RUNTIME_ARN:?AGENTCORE_RUNTIME_ARN is required}"
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
IMAGE="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/${REPOSITORY}:latest"

aws ecr describe-repositories --repository-names "$REPOSITORY" --region "$REGION" >/dev/null 2>&1 ||
  aws ecr create-repository --repository-name "$REPOSITORY" --region "$REGION" >/dev/null

aws ecr get-login-password --region "$REGION" |
  docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"
docker build --platform linux/amd64 -t "$IMAGE" .
docker push "$IMAGE"

cat >/tmp/apprunner-ecr-trust.json <<'JSON'
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"build.apprunner.amazonaws.com"},"Action":"sts:AssumeRole"}]}
JSON
aws iam get-role --role-name "$ACCESS_ROLE" >/dev/null 2>&1 ||
  aws iam create-role --role-name "$ACCESS_ROLE" \
    --assume-role-policy-document file:///tmp/apprunner-ecr-trust.json >/dev/null
aws iam attach-role-policy --role-name "$ACCESS_ROLE" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSAppRunnerServicePolicyForECRAccess

cat >/tmp/apprunner-instance-trust.json <<'JSON'
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"tasks.apprunner.amazonaws.com"},"Action":"sts:AssumeRole"}]}
JSON
aws iam get-role --role-name "$INSTANCE_ROLE" >/dev/null 2>&1 ||
  aws iam create-role --role-name "$INSTANCE_ROLE" \
    --assume-role-policy-document file:///tmp/apprunner-instance-trust.json >/dev/null

if [[ -f "$PASSWORD_FILE" ]]; then
  PASSWORD="$(<"$PASSWORD_FILE")"
else
  PASSWORD="$(openssl rand -hex 16)"
  printf '%s' "$PASSWORD" >"$PASSWORD_FILE"
  chmod 600 "$PASSWORD_FILE"
fi

cat >/tmp/apprunner-instance-policy.json <<JSON
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"bedrock-agentcore:InvokeAgentRuntime","Resource":["${AGENTCORE_RUNTIME_ARN}","${AGENTCORE_RUNTIME_ARN}/*"]}]}
JSON
aws iam put-role-policy --role-name "$INSTANCE_ROLE" \
  --policy-name InvokeTicketTriageAgent --policy-document file:///tmp/apprunner-instance-policy.json

ACCESS_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${ACCESS_ROLE}"
INSTANCE_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${INSTANCE_ROLE}"
AUTOSCALING_ARN="$(aws apprunner list-auto-scaling-configurations --region "$REGION" \
  --auto-scaling-configuration-name "$AUTOSCALING" \
  --query 'AutoScalingConfigurationSummaryList[?Status==`ACTIVE`].AutoScalingConfigurationArn | [0]' \
  --output text)"
if [[ "$AUTOSCALING_ARN" == "None" ]]; then
  AUTOSCALING_ARN="$(aws apprunner create-auto-scaling-configuration --region "$REGION" \
    --auto-scaling-configuration-name "$AUTOSCALING" --max-concurrency 100 \
    --min-size 1 --max-size 1 --query AutoScalingConfiguration.AutoScalingConfigurationArn \
    --output text)"
fi

cat >/tmp/apprunner-source.json <<JSON
{"ImageRepository":{
  "ImageIdentifier":"${IMAGE}",
  "ImageRepositoryType":"ECR",
  "ImageConfiguration":{
    "Port":"8080",
    "RuntimeEnvironmentVariables":{
      "AGENTCORE_RUNTIME_ARN":"${AGENTCORE_RUNTIME_ARN}",
      "APP_USERNAME":"admin",
      "APP_PASSWORD":"${PASSWORD}",
      "AWS_REGION":"${REGION}"
    }
  }
},"AutoDeploymentsEnabled":false,"AuthenticationConfiguration":{"AccessRoleArn":"${ACCESS_ROLE_ARN}"}}
JSON

SERVICE_ARN="$(aws apprunner list-services --region "$REGION" \
  --query "ServiceSummaryList[?ServiceName=='${SERVICE}'].ServiceArn | [0]" --output text)"
if [[ "$SERVICE_ARN" != "None" ]] &&
  [[ "$(aws apprunner describe-service --service-arn "$SERVICE_ARN" --region "$REGION" \
    --query Service.Status --output text)" == "CREATE_FAILED" ]]; then
  aws apprunner delete-service --service-arn "$SERVICE_ARN" --region "$REGION" >/dev/null
  while aws apprunner list-services --region "$REGION" \
    --query "ServiceSummaryList[?ServiceName=='${SERVICE}'] | length(@)" --output text |
    grep -qv '^0$'; do
    sleep 5
  done
  SERVICE_ARN="None"
fi
if [[ "$SERVICE_ARN" == "None" ]]; then
  aws apprunner create-service --service-name "$SERVICE" --region "$REGION" \
    --source-configuration file:///tmp/apprunner-source.json \
    --instance-configuration "Cpu=1 vCPU,Memory=2 GB,InstanceRoleArn=${INSTANCE_ROLE_ARN}" \
    --auto-scaling-configuration-arn "$AUTOSCALING_ARN" \
    --health-check-configuration Protocol=TCP,Interval=10,Timeout=5,HealthyThreshold=1,UnhealthyThreshold=5 \
    >/dev/null
else
  aws apprunner update-service --service-arn "$SERVICE_ARN" --region "$REGION" \
    --source-configuration file:///tmp/apprunner-source.json \
    --instance-configuration "Cpu=1 vCPU,Memory=2 GB,InstanceRoleArn=${INSTANCE_ROLE_ARN}" \
    --auto-scaling-configuration-arn "$AUTOSCALING_ARN" \
    >/dev/null
fi

for _ in {1..60}; do
  STATUS="$(aws apprunner describe-service --service-arn "$(
    aws apprunner list-services --region "$REGION" \
      --query "ServiceSummaryList[?ServiceName=='${SERVICE}'].ServiceArn | [0]" --output text
  )" --region "$REGION" --query Service.Status --output text)"
  echo "App Runner status: $STATUS"
  [[ "$STATUS" == "RUNNING" ]] && break
  [[ "$STATUS" == *FAILED ]] && exit 1
  sleep 10
done

aws apprunner describe-service --service-arn "$(
  aws apprunner list-services --region "$REGION" \
    --query "ServiceSummaryList[?ServiceName=='${SERVICE}'].ServiceArn | [0]" --output text
)" --region "$REGION" --query 'Service.{Url:ServiceUrl,Status:Status}' --output json
echo "Username: admin"
echo "Password: cat $PASSWORD_FILE"
