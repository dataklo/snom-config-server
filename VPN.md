# OpenVPN-Management für Snom D385

Zielsystem ist Firmware 10.1.241.12 mit UniFi UDM Pro. Die Vorlage
[config/vpn/vpn.cnf](config/vpn/vpn.cnf) nutzt UDP zu vpn.lbs-stb.de Port 1195.
`route-nopull` und die einzelne Route nach 192.168.11.0/24 lassen den lokalen
Standardweg für sipgate und RTP bestehen. Auf der UDM den Rückweg zum VPN-Netz
192.168.205.0/24 und Firewallregeln für die benötigten Managementdienste einrichten.
Sonstige Zugriffe und Verkehr zwischen Clients sperren. Lokale Netze dürfen sich
nicht mit den Management- oder Tunnelnetzen überschneiden. Cipher, SHA1, TLS-Auth
mit Richtung 1 und Zertifikate vorab mit dem tatsächlichen UniFi-Export abgleichen.
Die Vorlage wird bytegenau ausgeliefert. Kein redirect-gateway ergänzen.

## Hosting und Update

Bei einem Wechsel von `conf/vpn` vorhandene private Dateien vor dem Update per FTPS
nach `config/vpn` neben den XML-Ordnern kopieren. Vorhandene Zieldateien erhalten.
Bei leeren Altordnern genügt Schritt 3, danach die Dateien gemäß Schritt 4 hinterlegen.
Das Update erstellt `pass`, `state` und `clients` und lässt den alten Ordner unangetastet.

1. Nur `www/` als Domainziel zulassen. Auch über andere Domains, Aliase und
   Symlinks darf weder `conf/` noch `config/` erreichbar sein. HTTP am Hoster
   sperren. PHP 8 mit DOM benötigt Lesezugriff außerhalb des Webroots.
2. **Achtung:** Beide VPN-Endpunkte erfordern HTTPS, prüfen aber weder
   Benutzer noch Quelladresse. Jeder mit Zugriff und passender MAC kann
   private Schlüssel und VPN-Zugangsdaten herunterladen. Die MAC ist erratbar.
   Echte Pakete nur in einer abgeschotteten Provisionierungsumgebung oder
   hinter einer Geräteauthentifizierung des Hosters ausliefern, etwa mTLS.
   PHP benötigt HTTPS=on. Den Schutz der übrigen Dateien beibehalten.
3. Im aktualisierten Checkout auf dem LXC mit gespeicherter
   `/etc/snom-config/hosting.json` ausführen:

   ```bash
   sudo python3 ops/hosting.py --vpn-update
   ```

   Das überträgt die drei VPN-PHP-Dateien per FTPS und legt
   die Verzeichnisse an. Fehlt `config/vpn/vpn.cnf`, wird die Vorlage einmalig
   hochgeladen. Während des Updates keine parallelen Änderungen vornehmen. Vorhandene XML-, SIP- und VPN-Daten bleiben erhalten.
   Bei Neuinstallationen übernimmt der normale Installer diesen Schritt.
   Standardmäßig bleibt der GitHub-Sync für VPN deaktiviert.
4. Über den geschützten FTPS-Zugang im gleichen Ziel wie `www` die folgenden
   privaten Dateien separat hinterlegen. Die installierte Vorlage mit dem UniFi-Export abgleichen. Keine Schlüssel oder Passwortdateien ins Git-Repository legen.

```text
config/vpn/
  vpn.cnf
  ca.crt
  client.crt
  client.key
  ta.key
  pass/00041393D982.txt
  state/
  clients/00041393D982/client.crt   (optional als Paar)
  clients/00041393D982/client.key
www/
  vpn.php
  vpn-settings.php
  vpn-download.php
```

Private Dateien nur für den Deployment-Benutzer und PHP lesbar halten.
Nur das separate Verzeichnis `state` für PHP beschreibbar machen. Lokales
Dateisystem mit flock verwenden. Keine Symlinks. Pro Datei maximal 256 KiB.
Existiert ein Geräteverzeichnis in `clients`, sind beide individuellen Dateien
Pflicht. Individuelle Zertifikate sind vorzuziehen. Änderungen vollständig
vorbereiten und Dateien per Umbenennen austauschen. Bei zusammengehörigen
Schlüsselwechseln die Auslieferung während des Wechsels sperren.

## Telefon hinzufügen

Auf der UDM einen eigenen OpenVPN-Benutzer anlegen. Unter `pass/MAC.txt`
genau zwei nichtleere Zeilen ohne Kommentare oder BOM speichern, zuerst den
VPN-Benutzernamen, dann das VPN-Passwort. MAC großschreiben. In sipgate zu den vorhandenen `<setting-files>` hinzufügen:

```xml
<file url="https://snom.dataklo.de/vpn-settings.php?token={mac}"/>
```

Prüfen, ob sipgate bzw. die Firmware den Platzhalter in dieser Datei ersetzt.
Andernfalls pro Telefon die konkrete MAC einsetzen. Ein unersetzter Platzhalter ergibt HTTP 400.
Bei fehlender Passwortdatei
liefert der XML-Abruf 404, bei unvollständigem Paket 503. Private Pfade müssen
über HTTP auch weiterhin gesperrt sein.

## Aktualisierung und Diagnose

Einmalig die Download-URL erneut anfordern:

```text
https://snom.dataklo.de/vpn-settings.php?token=00041393D982&force=1
```

In XML als `&amp;force=1` schreiben. Nur der exakte Wert 1 übergeht die
Versionsentscheidung für diesen Abruf. Der gespeicherte Stand bleibt dabei
unverändert. Den Parameter bei regelmäßiger Provisionierung wieder entfernen.

Im PHP-Fehlerprotokoll des Hosters nach `snom-vpn` filtern. `device` sind
die ersten 16 Hexzeichen des SHA-256 der normalisierten MAC. `available=1`
bedeutet, dass diese Anfrage den Header `X-snom-vpn: available` enthielt.
Das ist keine Empfangsbestätigung. `url_offered` steht für eine XML-Antwort
mit URL, `current` für eine ohne. Erst eine separate Anfrage an `download`
mit `tar_sent` bedeutet, dass PHP das Archiv ohne erkannten Abbruch ausgegeben
hat. `failed` und `aborted` kennzeichnen Fehler und erkannte Verbindungsabbrüche.
Puffer und Proxys können spätere Abbrüche verbergen. Empfang und Installation
am Telefon anhand des Geräteprotokolls prüfen. Die Anwendung schreibt keine
URLs, Rohheader oder Zugangsdaten in diese Einträge. Zugriffsprotokolle des
Hosters separat ohne Querystrings und Anmeldeinformationen konfigurieren.


Die XML setzt `vpn_on` auf `perm="R"` und testweise `vpn_tarball_url` auf
`perm="RW"`. Der Parameter `v` ist der SHA-256-Wert des unkomprimierten TAR
mit den sechs Dateien einschließlich pass.txt. Die HMAC-SHA-256-Signatur
`sig` bindet Pfad, MAC und Version. PHP erzeugt den Signaturschlüssel
automatisch in `config/vpn/state/.signing-key`. Diese Datei privat halten
und bei mehreren PHP-Instanzen denselben Zustand verwenden. Alte, unsignierte
oder nach einem Paketwechsel veraltete URLs ergeben HTTP 403. Dann erneut
die XML abrufen. Vollständige URLs aus allen Zugriffsprotokollen ausschließen.

Die Signatur schützt die URL vor Veränderungen. Wer die XML für eine MAC
abrufen darf, kann auch eine gültige URL erhalten. Beide Endpunkte weiterhin
außerhalb von PHP absichern.

Nach dem Versand unterdrückt der Marker `state/MAC` weitere Angebote derselben
Version ohne Tagesablauf. Bestehende Marker bleiben gültig. Neue Paketdaten
erzeugen beim nächsten Abruf eine neue URL. Erkannte Übertragungsfehler setzen
keinen neuen Marker. Ein manueller TAR-Test zählt als Versand. Nach Werksreset
oder unbemerktem Übertragungsfehler einmalig `force=1` verwenden. Direkte
gültige Downloads bleiben für Wiederholungsversuche möglich.

Vor dem Rollout mit einem Testgerät die UDM-Verbindung, Zugriff aus dem
Managementnetz und den lokalen SIP/RTP-Weg bei aktivem Tunnel prüfen.
Die automatisierten Tests simulieren HTTPS.

## Optionaler Import vorhandener VPN-Dateien aus dem privaten Konfigurationsrepository

Nur für eine bereits vorhandene, vertrauenswürdige private Quelle. Bei Klartext
kann jeder mit Lesezugriff auch historische Schlüssel und Passwörter lesen.
Keine neuen Geheimnisse in Git ablegen. Bereits eingecheckte Geheimnisse
rotieren und künftig separat über geschütztes FTPS verwalten.

Im aktualisierten Checkout als root zuerst ohne Upload prüfen:

```bash
python3 ops/sync.py check-vpn
```

Der Import erkennt unter `config/vpn/` oder `Config/vpn/` die fünf zentralen
Dateien aus der Liste oben sowie `pass/00041393D982.txt` und optionale
`clients/00041393D982/client.crt` und `client.key`. Die MAC muss aus zwölf
Hexzeichen bestehen. Der Zielname verwendet Großbuchstaben. Nur im TAR heißt
die Datei `pass.txt`. Die Prüfung meldet Dateizahlen, keine Inhalte.
Fehlende Dateien werden gemeldet und können separat beim Hoster liegen.

Zur Aktivierung für force und Timer im selben Checkout:

```bash
install -m 0644 ops/{hosting,snapshot,sync}.py /opt/snom-config-server/ops/
touch /etc/snom-config/sync-vpn
python3 /opt/snom-config-server/ops/sync.py force
```

Git ersetzt dann gleichnamige Dateien, auch vpn.cnf. Vorher sichern.
Keine Löschsynchronisierung. Entfernte Geräte beim Hoster und an der UDM
separat sperren. Der Ordner state bleibt lokal beim Hoster. Zum Abschalten
die Datei /etc/snom-config/sync-vpn entfernen, auch vor einem Quellenwechsel.
