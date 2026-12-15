#!/usr/bin/env bash
# Run with isolated paths and simulated Ubuntu package/service management.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp"/{etc/snom-config,etc/systemd/system,ops}
cp ops/{*.py,snom-config-sync.*} "$tmp/ops/"
sed -e '/EUID/d' -e "s|/etc/|$tmp/etc/|g;s|/opt/|$tmp/opt/|g;s|/var/lib/|$tmp/var/lib/|g" ops/install.sh > "$tmp/ops/install.sh"
echo '{}' > "$tmp/etc/snom-config/hosting.json"
echo '{}' > "$tmp/etc/snom-config/source.json"
apt-get() { :; }
systemctl() { echo "$*" >> "$tmp/service.log"; }
python3() { echo "$*" >> "$tmp/steps.log"; }
printf '\nja\n\n7\n' | source "$tmp/ops/install.sh"
test "$(cat "$tmp/steps.log")" = 'ops/sync.py check'
grep -qx 'OnUnitActiveSec=7min' "$tmp/etc/systemd/system/snom-config-sync.timer"
grep -qx 'start snom-config-sync.service' "$tmp/service.log"
cmp ops/snapshot.py "$tmp/opt/snom-config-server/ops/snapshot.py"
echo 'Fortsetzen mit gespeicherter Quelle erfolgreich.'
