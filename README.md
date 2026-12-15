# Snom-Provisionierung über externes Webhosting

Auf einem frischen Ubuntu-26.04-LXC im Checkout `sudo bash ops/install.sh` ausführen.
Der Bootstrap `sudo bash install-ubuntu-ct.sh` lädt stattdessen den veröffentlichten main-Branch.

1. Nach der Paketinstallation zuerst FTP-Host, Benutzer, Passwort, Port und Zielordner angeben.
   Explizites FTPS mit gültigem Zertifikat, standardmäßig Port 21. Der Installer verwendet curl und bietet bei abgelehnter Anmeldung eine erneute Eingabe an. Der Pfad ist relativ zum Login,
   standardmäßig `snom`, mit `.` direkt im Login-Verzeichnis. Ein eigenes Ziel außerhalb aller Webroots verwenden.
2. Der Installer erstellt dort `www`, `config/fkey` und `config/global-settings` und lädt die PHP-Dateien hoch.
   Zugangsdaten liegen lokal in `/etc/snom-config/hosting.json` (0600).
3. Beim Hoster nur `www` als Domainziel setzen, HTTPS und HTTP Basic Auth aktivieren und erst dann bestätigen.
4. GitHub-SSH-URL, Branch, Intervall und Telefonzugang angeben. Den angezeigten öffentlichen Deploy Key
   im privaten Repository nur zum Lesen freigeben. Erwartet werden `config` oder `Config`, beide XML-Ordner
   mit je einer `default.xml` und eine `mac.json` oder `macs.json` mit einem JSON-Objekt.
5. Der erste Sync überträgt die XML-Dateien und die MAC-Zuordnung. Danach prüft der systemd-Timer
   standardmäßig alle 15 Minuten den Git-Stand. Status mit `journalctl -u snom-config-sync.service` prüfen.

Uploads ersetzen gleichnamige Dateien einzeln nach Größenprüfung per Umbenennung. Der Hoster muss SIZE und
Umbenennen mit Ersetzen unterstützen. Bei einem Abbruch kann ein Mischstand entstehen. Der nächste Lauf
versucht die Veröffentlichung erneut. Entfernte Dateien bleiben auf dem Webspace und müssen dort separat
gelöscht werden. Eine alte lokale Serverinstallation wird nicht automatisch deaktiviert.

Lokaler FTPS-Test mit pyftpdlib, pyOpenSSL und OpenSSL über `PYTHONPATH=ops python3 tests/ftps.py`.

## Webroot und Abruf

Kopiere nur die PHP-Dateien aus `public/` nach `www/`. Lege die privaten Daten daneben ab.
Die Domain muss ausschließlich auf `www/` zeigen.

```text
site/
├── config/
│   ├── fkey/default.xml
│   ├── global-settings/default.xml
│   └── mac.json
└── www/
    ├── bootstrap.php
    ├── fkey.php
    ├── global-settings.php
    ├── snomD385.php
    └── snomD785.php
```

PHP 8 mit DOM benötigt Lesezugriff auf `../config` (ggf. `open_basedir` prüfen).
Der Ordner darf über keine andere Domain, keinen Alias und keinen symbolischen Link öffentlich erreichbar sein.
Aktiviere HTTPS und HTTP Basic Auth beim Hoster vor dem Hochladen echter Daten.
Die PHP-Skripte selbst prüfen keine Zugangsdaten. Prüfe ohne Anmeldung auf HTTP 401
und mit Anmeldung auf HTTP 200 für `/fkey.php?file=default` und `/global-settings.php?file=default`.
Direkte Anfragen an `/config/mac.json` und `/config/fkey/default.xml` müssen auch angemeldet 403 oder 404 liefern.

Der Parameter `file` wählt einen Dateinamen mit optionaler Endung `.xml` im jeweiligen Unterordner.
Ohne Parameter gilt `default.xml`. Die MAC-Datei wird nicht über PHP ausgeliefert.
Ein lokaler Test mit Beispieldaten läuft über `bash tests/webroot.sh` (PHP CLI und curl).
