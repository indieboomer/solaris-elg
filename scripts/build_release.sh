#!/usr/bin/env bash
# Build, test and export a release image for Portainer.
#   usage: scripts/build_release.sh <version>      e.g. scripts/build_release.sh 0.1.0
set -euo pipefail
V="${1:?version required}"
cd "$(dirname "$0")/.."
docker build --build-arg ELG_VERSION="$V" -t "solaris-elg:$V" .
docker run --rm --entrypoint python "solaris-elg:$V" -m pytest -q -p no:cacheprovider tests
sed "s/image: solaris-elg:.*/image: solaris-elg:$V/" docker-compose.portainer.yml > /tmp/elg-stack.yml
docker compose -f /tmp/elg-stack.yml config -q
mkdir -p dist
docker save -o "dist/solaris-elg-$V.tar" "solaris-elg:$V"
cp /tmp/elg-stack.yml "dist/docker-compose.portainer.yml"
cp docs/PORTAINER.md dist/PORTAINER.md
{ docker image inspect "solaris-elg:$V" --format 'arch={{.Architecture}} os={{.Os}} local_image_id={{.Id}}'
  echo "config_digest=$(tar -xOf "dist/solaris-elg-$V.tar" manifest.json | python -c 'import sys,json;print(json.load(sys.stdin)[0]["Config"].rsplit("/",1)[-1])')"
  echo "# local_image_id is the OCI index digest with the containerd store (Docker Desktop);"
  echo "# a classic Docker engine (e.g. the Portainer host) reports the config digest as the image ID."
} > "dist/IMAGE-$V.txt"
(cd dist && sha256sum "solaris-elg-$V.tar" docker-compose.portainer.yml PORTAINER.md > SHA256SUMS)
ls -lh dist
