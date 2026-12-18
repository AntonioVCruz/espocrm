#!/usr/bin/env bash
set -euo pipefail
umask 077

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
: "${ESPOCRM_E2E_STATE_DIR:?Set an absolute private state directory outside the checkout}"
case "$ESPOCRM_E2E_STATE_DIR" in
    /*) ;;
    *) echo 'The state directory must be absolute.' >&2; exit 2 ;;
esac
mkdir -p "$ESPOCRM_E2E_STATE_DIR"
state_dir=$(cd "$ESPOCRM_E2E_STATE_DIR" && pwd)
case "$state_dir/" in
    "$repo_root/"*) echo 'Keep private state outside the checkout.' >&2; exit 2 ;;
esac
env_file="$state_dir/environment.env"
if [[ ! -f "$env_file" ]]; then
    command -v openssl >/dev/null
    {
        printf 'DATABASE_PASSWORD=%s\n' "$(openssl rand -hex 24)"
        printf 'DATABASE_ROOT_PASSWORD=%s\n' "$(openssl rand -hex 24)"
        printf 'ADMIN_PASSWORD=%s\n' "$(openssl rand -hex 24)"
        printf 'HTTP_PORT=%s\n' "${ESPOCRM_E2E_HTTP_PORT:-8097}"
    } > "$env_file"
fi
export SOURCE_SHA
SOURCE_SHA=$(git -C "$repo_root" rev-parse HEAD)
compose=(docker compose --project-name espocrm-testrigor-local --env-file "$env_file"
    -f "$repo_root/tests/E2E/docker/compose.yaml")
ready() {
    "${compose[@]}" exec -T app bin/command app-check
    "${compose[@]}" exec -T app bin/command config:get isInstalled | tr -d '\r' | grep -qx true
    # Fetch from inside the app network namespace; the published port is loopback only.
    "${compose[@]}" exec -T app php -r '
        $body = file_get_contents("http://127.0.0.1/");
        if ($body === false || stripos($body, "EspoCRM") === false) { exit(1); }
        echo "HTTP application shell ready\n";
    '
}
case "${1:-up}" in
    build) "${compose[@]}" build app ;;
    up)
        "${compose[@]}" up -d --build --wait --wait-timeout 360
        ready
        ;;
    status) "${compose[@]}" ps; ready ;;
    logs) "${compose[@]}" logs --tail 100 ;;
    restart)
        "${compose[@]}" restart
        "${compose[@]}" up -d --wait --wait-timeout 360
        ready
        ;;
    reset)
        [[ "${2:-}" == --confirm ]] || { echo 'reset --confirm clears only this Compose project; private credentials are preserved.' >&2; exit 2; }
        # Snapshot all application/database volumes before resetting this isolated project.
        backup_dir="$state_dir/backups/$(date -u +%Y%m%dT%H%M%SZ)"
        mkdir -p "$backup_dir"
        "${compose[@]}" stop app
        "${compose[@]}" exec -T db sh -c 'exec mariadb-dump -u root -p"$MARIADB_ROOT_PASSWORD" --all-databases' > "$backup_dir/database.sql"
        "${compose[@]}" cp app:/var/www/html/data "$backup_dir/data"
        "${compose[@]}" cp app:/var/www/html/custom "$backup_dir/custom"
        "${compose[@]}" cp app:/var/www/html/client/custom "$backup_dir/client-custom"
        "${compose[@]}" down --volumes
        "${compose[@]}" up -d --wait --wait-timeout 360
        ready
        ;;
    *) echo 'Usage: install-espocrm.sh {build|up|status|logs|restart|reset --confirm}' >&2; exit 2 ;;
esac
