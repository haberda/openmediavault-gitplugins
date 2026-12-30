#!/bin/sh
# Build the package in a Debian trixie container and put it into dist/.
set -e
cd "$(dirname "$0")"
ENGINE=$(command -v podman || command -v docker)
IMAGE=omv-gitplugins-build:trixie
"$ENGINE" image inspect "$IMAGE" >/dev/null 2>&1 || "$ENGINE" build -t "$IMAGE" - <<'DOCKERFILE'
FROM docker.io/library/debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential debhelper lintian python3 python3-yaml git
DOCKERFILE
mkdir -p dist
"$ENGINE" run --rm -v "$PWD:/src:ro,z" -v "$PWD/dist:/out:z" "$IMAGE" sh -c '
    mkdir -p /b/pkg && cd /b/pkg && tar -C /src --exclude=./.git --exclude=./dist -cf - . | tar -xf - &&
    { dpkg-buildpackage -us -uc -b >/tmp/log 2>&1 || { cat /tmp/log; exit 1; }; } &&
    grep -E "^(Ran|OK)" /tmp/log; lintian --fail-on error ../*.changes; cp ../*.deb /out/'
ls -l dist/
