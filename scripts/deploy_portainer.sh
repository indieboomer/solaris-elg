#!/usr/bin/env bash
# Deploy a release .tar to Portainer through its API: load the image, create or update the
# stack "solaris-elg", wait for /health. The token is read from a file outside the repository.
#   usage: scripts/deploy_portainer.sh <version>
#   env:   PORTAINER_URL (default http://192.168.10.19:9000), PORTAINER_ENV_FILE
#          (default ~/.portainer-elg.env with PORTAINER_TOKEN=...), PORTAINER_ENDPOINT (default: first)
set -euo pipefail
V="${1:?version required}"
cd "$(dirname "$0")/.."
URL="${PORTAINER_URL:-http://192.168.10.19:9000}"; API="$URL/api"
T=$(grep "^PORTAINER_TOKEN=" "${PORTAINER_ENV_FILE:-$HOME/.portainer-elg.env}" | head -1 | cut -d= -f2- | tr -d '\r" ')
H=(-H "X-API-Key: $T")
EP="${PORTAINER_ENDPOINT:-$(curl -sf "${H[@]}" "$API/endpoints" | python -c 'import sys,json;print(json.load(sys.stdin)[0]["Id"])')}"
(cd dist && sha256sum -c SHA256SUMS)
echo "loading image solaris-elg:$V into endpoint $EP"
curl -sf -m 1800 "${H[@]}" -H "Content-Type: application/x-tar" --data-binary "@dist/solaris-elg-$V.tar" \
  "$API/endpoints/$EP/docker/images/load?quiet=1"; echo
STACK=$(sed "s/image: solaris-elg:.*/image: solaris-elg:$V/" docker-compose.portainer.yml)
SID=$(curl -sf "${H[@]}" "$API/stacks" | python -c 'import sys,json;print(next((s["Id"] for s in json.load(sys.stdin) if s["Name"]=="solaris-elg"),""))')
if [ -z "$SID" ]; then
  python -c 'import json,sys;print(json.dumps({"name":"solaris-elg","stackFileContent":sys.stdin.read(),"env":[]}))' <<<"$STACK" |
    curl -sf "${H[@]}" -H "Content-Type: application/json" --data-binary @- "$API/stacks/create/standalone/string?endpointId=$EP" >/dev/null
  echo "stack created"
else
  ENV=$(curl -sf "${H[@]}" "$API/stacks/$SID" | python -c 'import sys,json;print(json.dumps(json.load(sys.stdin).get("Env") or []))')
  python -c 'import json,sys;print(json.dumps({"stackFileContent":sys.stdin.read(),"env":json.loads(sys.argv[1]),"prune":False,"pullImage":False}))' "$ENV" <<<"$STACK" |
    curl -sf -X PUT "${H[@]}" -H "Content-Type: application/json" --data-binary @- "$API/stacks/$SID?endpointId=$EP" >/dev/null
  echo "stack $SID updated (environment variables and volume kept)"
fi
HOST=$(python -c 'import sys,urllib.parse;print(urllib.parse.urlparse(sys.argv[1]).hostname)' "$URL")
for i in $(seq 1 40); do curl -sf -m 5 "http://$HOST:${ELG_PORT:-8091}/health" && echo && exit 0; sleep 3; done
echo "health check failed" >&2; exit 1
