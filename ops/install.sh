#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="/opt/snom-config-server"
REPO_SSH_URL="git@github.com:dataklo/lbs-snom-config.git"
BRANCH="main"
SYNC_INTERVAL_MIN="15"

die() { printf 'FEHLER: %s\n' "$*" >&2; exit 1; }
prompt() { local __name="$1" __text="$2" __default="$3" __value; read -r -p "$__text [$__default]: " __value; printf -v "$__name" '%s' "${__value:-$__default}"; }
secret() { local __name="$1" __text="$2" __value; read -r -s -p "$__text: " __value; echo; [[ -n "$__value" ]] || die "$__text darf nicht leer sein."; printf -v "$__name" '%s' "$__value"; }
[[ "$EUID" -eq 0 ]] || die "Bitte als root ausführen."

echo "=== Snom Config Server – Ubuntu/Proxmox-CT Installer ==="
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl python3 git openssh-client util-linux
python3 "$SOURCE_DIR/ops/hosting.py" setup

read -r -p "Domain nur auf www gesetzt, HTTPS und HTTP-Passwortschutz aktiv [ja/Nein]? " protected
[[ "$protected" == ja ]] || die "Vor der Git-Synchronisation Webzugriff absichern und Installation wiederholen."

prompt REPO_SSH_URL "Privates Config-Repo (SSH URL)" "$REPO_SSH_URL"
prompt BRANCH "Git Branch" "$BRANCH"
prompt SYNC_INTERVAL_MIN "Sync-Intervall in Minuten" "$SYNC_INTERVAL_MIN"
prompt PHONE_HTTP_USER "Telefon-HTTP Benutzername für die XML" "root"
secret PHONE_HTTP_PASS "Telefon-HTTP Passwort für die XML"

[[ "$SYNC_INTERVAL_MIN" =~ ^[1-9][0-9]*$ ]] || die "Das Sync-Intervall muss eine positive Ganzzahl sein."

install -d -m 0700 /var/lib/snom-config-server
install -d -m 0755 "$APP_DIR/ops"
if [[ "$APP_DIR" != "$SOURCE_DIR" ]]; then
  install -m 0755 "$SOURCE_DIR/ops/sync-config.sh" "$APP_DIR/ops/"
  install -m 0644 "$SOURCE_DIR"/ops/{hosting.py,snom-config-sync.service,snom-config-sync.timer} "$APP_DIR/ops/"
fi
KEY_PATH=/etc/snom-config/config_repo_ed25519
if [[ ! -f "$KEY_PATH" ]]; then ssh-keygen -q -t ed25519 -C "snom-config-deploy@$(hostname)" -f "$KEY_PATH" -N ''; fi
chmod 0600 "$KEY_PATH"; chmod 0644 "$KEY_PATH.pub"

echo
echo "======================================================================"
echo "Diesen PUBLIC KEY jetzt im privaten Config-Repo als Read-only Deploy Key hinterlegen:"
echo "GitHub: Repository > Settings > Deploy keys > Add deploy key"
echo "----------------------------------------------------------------------"
cat "$KEY_PATH.pub"
echo "======================================================================"
echo
read -r -p "Wenn der Public Key bei GitHub hinterlegt ist, Enter drücken: " _

ssh-keyscan -H github.com > /etc/snom-config/known_hosts 2>/dev/null || die "GitHub Host-Key konnte nicht geladen werden (DNS/Netz prüfen)."
chmod 0644 /etc/snom-config/known_hosts
SSH_COMMAND="ssh -i $KEY_PATH -o IdentitiesOnly=yes -o UserKnownHostsFile=/etc/snom-config/known_hosts -o StrictHostKeyChecking=yes"
until GIT_SSH_COMMAND="$SSH_COMMAND" git ls-remote --exit-code --heads "$REPO_SSH_URL" "$BRANCH" >/dev/null 2>&1; do
  read -r -p "Repo noch nicht erreichbar. Deploy Key hinterlegt? Mit Enter erneut prüfen (q = Abbruch): " retry
  [[ "$retry" != q ]] || die "Installation abgebrochen."
done

(
umask 077
{
  printf 'REPO_SSH_URL=%q\n' "$REPO_SSH_URL"
  printf 'BRANCH=%q\n' "$BRANCH"
  printf 'KEY_PATH=%q\n' "$KEY_PATH"
  printf 'KNOWN_HOSTS=%q\n' /etc/snom-config/known_hosts
  printf 'PHONE_SECRETS=%q\n' /etc/snom-config/phone.env
} > /etc/snom-config/sync.env
{
  printf 'PHONE_HTTP_USER=%q\n' "$PHONE_HTTP_USER"
  printf 'PHONE_HTTP_PASS=%q\n' "$PHONE_HTTP_PASS"
} > /etc/snom-config/phone.env
chmod 0600 /etc/snom-config/{sync,phone}.env
)

sed -e "s|@APP_DIR@|$APP_DIR|g" "$APP_DIR/ops/snom-config-sync.service" > /etc/systemd/system/snom-config-sync.service
sed "s|OnUnitActiveSec=15min|OnUnitActiveSec=${SYNC_INTERVAL_MIN}min|" "$APP_DIR/ops/snom-config-sync.timer" > /etc/systemd/system/snom-config-sync.timer
systemctl daemon-reload
systemctl start snom-config-sync.service
systemctl enable snom-config-sync.timer
systemctl restart snom-config-sync.timer
echo "Installation abgeschlossen. FTPS-Synchronisation alle $SYNC_INTERVAL_MIN Minuten."
