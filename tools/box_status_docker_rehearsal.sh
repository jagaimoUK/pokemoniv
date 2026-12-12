#!/usr/bin/env bash
# Test only: two production-target images, one disposable data volume, no external network at runtime.
set -euo pipefail
old=$(realpath "${1:?old checkout required}")
new=$(realpath "${2:?candidate checkout required}")
old_sha="${3:?old SHA required}"
new_sha="${4:?candidate SHA required}"
test "$(git -C "$old" rev-parse HEAD)" = "$old_sha"
test "$(git -C "$new" rev-parse HEAD)" = "$new_sha"
probe="$(dirname "$(realpath "$0")")/box_status_docker_rehearsal_probe.py"
scratch=$(mktemp -d "${RUNNER_TEMP:-/tmp}/box228-image.XXXXXX")
suffix="${scratch##*.}"
container="box228-test-${suffix,,}"
volume="box228-data-${suffix,,}"
old_tag="box228-test-old:${suffix,,}"
new_tag="box228-test-new:${suffix,,}"
cleanup() {
  rc=$?
  if ((rc != 0)); then
    docker logs --tail 30 "$container" 2>&1 || true
    docker exec "$container" tail -n 20 /tmp/pvpoke-web.log /tmp/pvpoke-app.log 2>&1 || true
  fi
  docker rm -f "$container" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker build --target production --tag "$old_tag" "$old"
docker build --target production --tag "$new_tag" "$new"
old_id=$(docker image inspect --format '{{.Id}}' "$old_tag")
new_id=$(docker image inspect --format '{{.Id}}' "$new_tag")
test "$old_id" != "$new_id"
printf 'Image identities: baseline %s (%s); candidate %s (%s)\n' "$old_id" "$old_sha" "$new_id" "$new_sha"
docker volume create "$volume" >/dev/null
run_stage() {
  local image=$1 stage=$2
  # Only synthetic configuration; no host bind, published port, cloud credential, or docker socket.
  docker run -d --name "$container" --network none \
    -v "$volume:/rehearsal" \
    -e RAILWAY_VOLUME_MOUNT_PATH=/rehearsal \
    -e PVP_ARCHIVE_DIR=/rehearsal/pvpoke_archives \
    -e PVP_API_KEY=synthetic-rehearsal-only-not-a-secret-228 "$image" >/dev/null
  test "$(docker inspect --format '{{.Image}}' "$container")" = "$image"
  docker exec -i --user appuser "$container" python - "$stage" < "$probe"
  docker stop -t 20 "$container" >/dev/null
  docker rm "$container" >/dev/null
}
run_stage "$old_id" seed
run_stage "$new_id" upgrade
run_stage "$old_id" rollback
echo 'DOCKER IMAGE REHEARSAL PASS: old -> new -> old by exact image ID; synthetic data only; no production or Android deployment'
