# Snom-Provisionierung über externes Webhosting

Auf einem frischen Ubuntu-26.04-LXC im Checkout `sudo bash ops/install.sh` ausführen.
Der Bootstrap `sudo bash install-ubuntu-ct.sh` lädt stattdessen den veröffentlichten main-Branch.

1. Nach der Paketinstallation zuerst FTP-Host, Benutzer, Passwort, Port und Zielordner angeben.
   Explizites FTPS mit gültigem Zertifikat, standardmäßig Port 21. Der Installer verwendet curl und bietet bei abgelehnter Anmeldung eine erneute Eingabe an. Der Pfad ist relativ zum Login,
   standardmäßig `snom`, mit `.` direkt im Login-Verzeichnis. Ein eigenes Ziel außerhalb aller Webroots verwenden.
2. Der Installer erstellt dort `www`, `config/fkey`, `config/global-settings` und `config/sip-settings` und lädt die PHP-Dateien hoch.
   Zugangsdaten liegen lokal in `/etc/snom-config/hosting.json` (0600).
3. Beim Hoster nur `www` als Domainziel setzen, HTTPS und HTTP Basic Auth aktivieren und erst dann bestätigen.
4. Für ein bestehendes FTPS-Ziel beim Neustart **1 = Fortsetzen** wählen.
   Damit bleiben PHP und Zugangsdaten unverändert. Für PHP-Updates Option 2 wählen.
5. GitHub-Repository und Branch angeben. Der Abruf erfolgt über die GitHub REST API.
   Ein Fine-grained Token mit **Contents → Read-only** für das private Repository genügt.
   Token verdeckt eingeben oder `@/root/token.txt` für eine lokale, nur für root lesbare Datei.
   Für die GitHub-Anmeldung werden keine Schreibrechte benötigt. Bei HTTP 401 den eingegebenen
   Token und dessen Ablauf prüfen, bei 403 Freigabe und API-Limit, bei 404 auch den Branchnamen.
6. Nach erfolgreicher Branchprüfung den Telefonzugang eingeben. Die Einrichtung prüft das Archiv
   vor dem Speichern der Quelle. Anschließend das Intervall in Minuten wählen (Standard 15).

## Betrieb und Wiederanlauf

Der öffentliche Bootstrap nutzt Git über HTTPS nur zum Laden der Anwendung. Der laufende Dienst
fragt den Branch bei `api.github.com` ab und lädt bei Änderungen ein ZIP zum konkreten Commit
über HTTPS von GitHub und `codeload.github.com`. Beide Hosts müssen erreichbar sein.
SSH-Schlüssel und alte Git-Einstellungen werden für den Abruf nicht verwendet.
Die API erhält den Token ausschließlich als HTTP-Header. Der Download folgt nur HTTPS-Weiterleitungen
zu codeload.github.com und sendet den Token dabei nicht mit.

Erwartet wird `config` oder `Config` im Hauptverzeichnis, mit `fkey/default.xml`,
`global-settings/default.xml` und einer `mac.json` oder `macs.json` als JSON-Objekt.
Optional ist `sip-settings` mit `default.xml`. Weitere XML-Dateien in diesen Ordnern sind erlaubt. Archiv und ausgewählte entpackte
Dateien dürfen jeweils höchstens 32 MiB umfassen. Der Dienst ersetzt vorhandene Elemente
`http_user` und `http_pass` in `global-settings/default.xml` in der temporären Kopie.

```bash
# Quelle prüfen ohne Upload
sudo python3 /opt/snom-config-server/ops/sync.py check
# Normalen Lauf anfordern
sudo systemctl start snom-config-sync.service
# Unveränderten Stand erneut übertragen
sudo python3 /opt/snom-config-server/ops/sync.py force
sudo journalctl -u snom-config-sync.service -n 30 --no-pager
sudo systemctl list-timers snom-config-sync.timer
```

Der Dienst merkt sich einen Commit erst nach erfolgreicher Übertragung. Bei geänderten
Zugangsdaten oder einem abgebrochenen Upload wird auch derselbe Commit erneut übertragen.
Bei einem Fehler im ersten Upload bleibt der Timer für den nächsten Versuch aktiv.

Uploads ersetzen gleichnamige Dateien einzeln nach Größenprüfung per Umbenennung. Der Hoster muss SIZE und
Umbenennen mit Ersetzen unterstützen. Bei einem Abbruch kann ein Mischstand entstehen. Der nächste Lauf
versucht die Veröffentlichung erneut. Entfernte Dateien bleiben auf dem Webspace und müssen dort separat
gelöscht werden. Eine alte lokale Serverinstallation wird nicht automatisch deaktiviert.

## Tests

```bash
bash tests/install.sh
PYTHONPATH=ops python3 tests/test_snapshot.py
# Lokaler FTPS-Server benötigt pyftpdlib, pyOpenSSL, OpenSSL und curl
PYTHONPATH=ops python3 tests/ftps.py
# Zusätzlich echte öffentliche GitHub-Beispieldaten an lokalen FTPS-Server übertragen
SNOM_TEST_PUBLIC=1 PYTHONPATH=ops python3 tests/ftps.py
```

## Webroot und Abruf

Kopiere nur die PHP-Dateien aus `public/` nach `www/`. Lege die privaten Daten daneben ab.
Die Domain muss ausschließlich auf `www/` zeigen.

```text
site/
├── config/
│   ├── fkey/default.xml
│   ├── global-settings/default.xml
│   ├── sip-settings/default.xml (optional)
│   └── mac.json
└── www/
    ├── bootstrap.php
    ├── fkey.php
    ├── global-settings.php
    ├── sip-settings.php
    ├── snomD385.php
    └── snomD785.php
```

PHP 8 mit DOM benötigt Lesezugriff auf `../config` (ggf. `open_basedir` prüfen).
Der Ordner darf über keine andere Domain, keinen Alias und keinen symbolischen Link öffentlich erreichbar sein.
Aktiviere HTTPS und HTTP Basic Auth beim Hoster vor dem Hochladen echter Daten.
Die PHP-Skripte selbst prüfen keine Zugangsdaten. Prüfe ohne Anmeldung auf HTTP 401
und mit Anmeldung auf HTTP 200 für `/fkey.php?file=default` und `/global-settings.php?file=default`.
Bei vorhandener SIP-Konfiguration auch `/sip-settings.php?file=default` prüfen.
Direkte Anfragen an `/config/mac.json` und `/config/fkey/default.xml` müssen auch angemeldet 403 oder 404 liefern.

Der Parameter `file` wählt einen Dateinamen mit optionaler Endung `.xml` im jeweiligen Unterordner.
Ohne Parameter gilt `default.xml`. Die MAC-Datei wird nicht über PHP ausgeliefert.
Ein lokaler Test mit Beispieldaten läuft über `bash tests/webroot.sh` (PHP CLI und curl).

## SIP-Einstellungen nachrüsten

Im aktualisierten Checkout `sudo bash ops/install.sh` ausführen und beim bestehenden
FTPS-Ziel Option 2 wählen, damit auch `www/sip-settings.php` hochgeladen wird.
Im Konfigurationsrepository `Config/sip-settings/default.xml` anlegen.
In der Provisionierungsdatei unter `<setting-files>` ergänzen:

```xml
<file url="https://snom.dataklo.de/sip-settings.php?file=default"/>
```

Der Dienst überträgt die SIP-XML unverändert. Gemeinsame Dateien eignen sich
für den SIP-Server. Individuelle SIP-Zugangsdaten gehören in die geschützte
gerätespezifische Konfiguration. Der Endpunkt prüft keine MAC-Zuordnung.

## OpenVPN für die Verwaltung des Snom D385

[Einrichtung, Update und Wiederherstellung](VPN.md). Die VPN-Endpunkte sind optional.
Lokaler Integrationstest mit Python 3 und PHP 8 mit DOM aus dem Checkout: `python3 tests/vpn.py`.

[VPN-Benutzer zentral in JSON verwalten und mit age verschlüsseln](VPN.md#zentrale-vpn-benutzer)
