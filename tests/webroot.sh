#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
site=$(mktemp -d)
trap 'if [[ -n ${pid:-} ]]; then kill "$pid" 2>/dev/null || true; fi; rm -rf "$site"' EXIT
cp -r public "$site/www"
cp -r example-config-repo/Config "$site/config"
mv "$site/config/macs.json" "$site/config/mac.json"
ln -s ../global-settings/default.xml "$site/config/fkey/link.xml"
base=http://127.0.0.1:18083
env -u DATA_DIR AUDIT_LOG_PATH="$site/audit.log" php -d variables_order=EGPCS -S 127.0.0.1:18083 -t "$site/www" >"$site/server.log" 2>&1 &
pid=$!
for i in {1..50}; do
    [[ -s "$site/server.log" ]] && break
    sleep .1
done
kill -0 "$pid" || { cat "$site/server.log"; exit 1; }
check_http() {
    local status
    status=$(curl -sS -o "$site/body" -w '%{http_code}' "$base/$2")
    [[ "$status" == "$1" ]] || { echo "$2 HTTP $status, erwartet $1"; exit 1; }
}
for endpoint in fkey global-settings sip-settings; do
    for suffix in '' '?file=default' '?file=default.xml'; do
        check_http 200 "$endpoint.php$suffix"
        cmp "$site/body" "$site/config/$endpoint/default.xml"
    done
    check_http 404 "config/$endpoint/default.xml"
    check_http 400 "$endpoint.php?file=..%2Fdefault"
    check_http 400 "$endpoint.php?file%5B%5D=default"
done
check_http 404 config/mac.json
check_http 404 'fkey.php?file=link'
check_http 404 'fkey.php?file=missing'
echo "Webroot und XML-Abruf erfolgreich geprüft."
