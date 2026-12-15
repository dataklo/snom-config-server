#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Bitte als root starten." >&2; exit 1; }
cd "$(dirname "$0")/.."
app=/opt/snom-config-server
conf=/etc/snom-config
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl python3

install -d -m 0700 "$conf" /var/lib/snom-config-server
if [[ -s "$conf/hosting.json" ]]; then
    read -r -p "FTPS gespeichert. 1 = Fortsetzen, 2 = neu einrichten und PHP hochladen [1]: " choice
    case "${choice:-1}" in
        1) echo "FTPS-Einstellungen bleiben erhalten." ;;
        2) python3 ops/hosting.py setup ;;
        *) exit 1 ;;
    esac
else
    python3 ops/hosting.py setup
fi
read -r -p "Nur www öffentlich, HTTPS und HTTP-Passwortschutz aktiv [ja/Nein]? " answer
[[ "$answer" == ja ]] || exit 1

choice=2
if [[ -s "$conf/source.json" ]]; then
    read -r -p "Quelle gespeichert. 1 = prüfen und weiterverwenden, 2 = neu einrichten [1]: " choice
fi
case "${choice:-1}" in
    1) python3 ops/sync.py check ;;
    2) python3 ops/sync.py setup ;;
    *) exit 1 ;;
esac
read -r -p "Sync-Intervall in Minuten [15]: " minutes
minutes=${minutes:-15}
[[ "$minutes" =~ ^[1-9][0-9]*$ ]] || { echo "Ungültiges Intervall."; exit 1; }

install -d -m 0755 "$app/ops"
if [[ "$(pwd -P)" != "$app" ]]; then
    install -m 0644 ops/{hosting,snapshot,sync}.py "$app/ops/"
fi
install -m 0644 ops/snom-config-sync.service /etc/systemd/system/
sed "s/OnUnitActiveSec=.*/OnUnitActiveSec=${minutes}min/" ops/snom-config-sync.timer > /etc/systemd/system/snom-config-sync.timer
systemctl daemon-reload
systemctl enable snom-config-sync.timer
systemctl restart snom-config-sync.timer
if ! systemctl start snom-config-sync.service; then
    journalctl -u snom-config-sync.service -n 12 --no-pager
    exit 1
fi
echo "Erster Lauf erfolgreich. Intervall: $minutes Minuten."
