#!/usr/bin/env bash
# Läuft im Container. Aufruf: tracker-install.sh install|update
set -euo pipefail

APP=/opt/schulausfall-tracker
DATA=/var/lib/schulausfall-tracker
REPO=https://github.com/betterbitsbites/schulausfall-tracker.git
BRANCH=main
KEEP_BACKUPS=10
PORT=8090

msg() { printf '\e[1;34m»\e[0m %s\n' "$*"; }

flask_cmd() {
  runuser -u tracker -- env TRACKER_DATA_DIR="$DATA" TZ=Europe/Berlin "$APP/.venv/bin/flask" --app tracker.wsgi "$@"
}

health() {
  for _ in $(seq 1 30); do
    if curl -fs -o /dev/null "http://127.0.0.1:$PORT/"; then return 0; fi
    sleep 1
  done
  echo "Dienst antwortet nicht – siehe: journalctl -u schulausfall-tracker -n 50" >&2
  return 1
}

install_app() {
  msg "Pakete installieren"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq python3-venv python3-pip git sqlite3 curl ca-certificates >/dev/null
  ln -sf /usr/share/zoneinfo/Europe/Berlin /etc/localtime
  echo "Europe/Berlin" > /etc/timezone

  id tracker >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin tracker
  if [ ! -d "$APP/.git" ]; then
    msg "Code holen"
    git clone -q --branch "$BRANCH" "$REPO" "$APP"
  fi

  msg "Python-Umgebung einrichten"
  python3 -m venv "$APP/.venv"
  "$APP/.venv/bin/pip" install -q --upgrade pip
  rm -rf "$APP/build"
  "$APP/.venv/bin/pip" install -q "$APP"

  install -d -m 0700 -o tracker -g tracker "$DATA" "$DATA/backups"
  if [ ! -f "$DATA/config.toml" ]; then
    install -m 0600 -o tracker -g tracker "$APP/install/config.toml.beispiel" "$DATA/config.toml"
  fi

  install -m 0644 "$APP/install/schulausfall-tracker.service" /etc/systemd/system/schulausfall-tracker.service
  cat > /usr/local/bin/update <<'UPD'
#!/usr/bin/env bash
exec bash /opt/schulausfall-tracker/install/tracker-install.sh update
UPD
  chmod 0755 /usr/local/bin/update

  systemctl daemon-reload
  systemctl enable -q --now schulausfall-tracker
  health

  local ausgabe
  ausgabe=$(flask_cmd admin-passwort --zufall --nur-wenn-leer)
  if [[ "$ausgabe" == "Passwort gesetzt: "* ]]; then
    echo
    echo "  Verwaltung: http://$(hostname -I | awk '{print $1}'):$PORT/admin  Passwort '${ausgabe#Passwort gesetzt: }'  (bitte notieren)"
  fi
}

update_app() {
  [ -d "$APP/.git" ] || { echo "Nicht installiert." >&2; exit 1; }
  if [ -f "$DATA/tracker.db" ]; then
    local file
    file="$DATA/backups/tracker-$(date +%F-%H%M%S).db"
    msg "Datenbank sichern: $file"
    sqlite3 "$DATA/tracker.db" ".backup '$file'"
    chown tracker:tracker "$file"
    chmod 0600 "$file"
    # shellcheck disable=SC2012
    ls -1t "$DATA"/backups/tracker-*.db | tail -n +$((KEEP_BACKUPS + 1)) | xargs -r rm -f
  fi
  msg "Neue Version holen"
  git -C "$APP" fetch -q origin "$BRANCH"
  git -C "$APP" reset -q --hard "origin/$BRANCH"
  rm -rf "$APP/build"
  "$APP/.venv/bin/pip" install -q "$APP"
  install -m 0644 "$APP/install/schulausfall-tracker.service" /etc/systemd/system/schulausfall-tracker.service
  systemctl daemon-reload
  msg "Dienst neu starten (Datenbank-Migration läuft beim Start)"
  systemctl restart schulausfall-tracker
  health
  msg "Version: $("$APP/.venv/bin/pip" show schulausfall-tracker | awk '/^Version/{print $2}')"
}

case "${1:-}" in
  install) install_app ;;
  update) update_app ;;
  *) echo "Aufruf: $0 install|update" >&2; exit 2 ;;
esac
