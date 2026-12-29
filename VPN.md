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

Bei sipgate genügt `vpn-settings.php?token={mac}`. Jede gültige Anfrage
liefert die Download-URL, auch nach einem Neustart. Ein vorhandenes
`force=1` wird nur noch protokolliert. Alte MAC-Marker werden ignoriert.
Ob das Telefon bei identischer URL erneut herunterlädt, hängt von der
Firmware ab. Die Download-Anfragen über mehrere Intervalle prüfen.

Im PHP-Fehlerprotokoll des Hosters nach `snom-vpn` filtern. `device` sind
die ersten 16 Hexzeichen des SHA-256 der normalisierten MAC. `available=1`
bedeutet, dass diese Anfrage den Header `X-snom-vpn: available` enthielt.
Das ist keine Empfangsbestätigung. `url_offered` steht für eine XML-Antwort
mit URL. Erst eine separate Anfrage an `download`
mit `tar_sent` bedeutet, dass PHP das Archiv ohne erkannten Abbruch ausgegeben
hat. `failed` und `aborted` kennzeichnen Fehler und erkannte Verbindungsabbrüche.
Puffer und Proxys können spätere Abbrüche verbergen. Empfang und Installation
am Telefon anhand des Geräteprotokolls prüfen. Die Anwendung schreibt keine
URLs, Rohheader oder Zugangsdaten in diese Einträge. Zugriffsprotokolle des
Hosters separat ohne Querystrings und Anmeldeinformationen konfigurieren.


Die XML setzt `vpn_on` auf `perm="R"` und testweise `vpn_tarball_url` auf
`perm="RW"`. Der Download hat nur einen Parameter `token=MAC.SIGNATUR`.
Die HMAC-SHA-256-Signatur bindet Pfad, MAC und den SHA-256-Wert des
unkomprimierten TAR. Bei unveränderten Daten bleibt die URL gleich.
Bisherige signierte Links mit separatem `v` und `sig` bleiben gültig,
solange die Paketversion stimmt. PHP erzeugt den Signaturschlüssel
automatisch in `config/vpn/state/.signing-key`. Diese Datei privat halten
und bei mehreren PHP-Instanzen denselben Zustand verwenden. Unsignierte
oder nach einem Paketwechsel veraltete URLs ergeben HTTP 403. Dann erneut
die XML abrufen. Vollständige URLs aus allen Zugriffsprotokollen ausschließen.

Die Signatur schützt die URL vor Veränderungen. Wer die XML für eine MAC
abrufen darf, kann auch eine gültige URL erhalten. Beide Endpunkte weiterhin
außerhalb von PHP absichern.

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

## Zentrale VPN-Benutzer

[Vorlage mit Platzhaltern](vpn-users.example.json) außerhalb des Git-Checkouts
als `vpn-users.json` speichern. Pro MAC sind `name`, `username` und `password`
nichtleere, einzeilige Zeichenketten. `enabled` ist optional und standardmäßig
`true`. MACs dürfen klein oder groß und mit Bindestrichen oder Doppelpunkten
geschrieben werden. Doppelte Geräte, ungültige Einträge und Dateien über
256 KiB werden beim Sync abgelehnt. Meldungen enthalten nur Zähler und Fehlerarten.

PHP liest `config/vpn/vpn-users.json` außerhalb des Webroots. Der JSON-Eintrag
hat Vorrang vor `pass/MAC.txt`. Ohne Eintrag gilt die bisherige TXT-Datei.
Bei `enabled: false` antworten XML und Download mit 404, selbst wenn eine TXT
existiert. Löschen eines Eintrags kann eine alte TXT reaktivieren. Alte Dateien
nach der Migration auch beim Hoster entfernen. Bei einer Sperre zusätzlich den
VPN-Benutzer auf der UDM deaktivieren, da verteilte Pakete weiter funktionieren.
Eine fehlerhafte JSON auf dem Hoster führt zu HTTP 503. Ein fehlgeschlagener
Git-Import lässt die vorherigen Daten aktiv.

Das TAR enthält nur die zwei Zeilen für das angefragte Gerät in `pass.txt`.
Der Anzeigename beeinflusst die Signatur nicht. Der JSON-Import ändert keinen
Zugangsschutz. Beide Endpunkte vor Einsatz mit echten Daten absichern.

### Verschlüsselter Git-Import mit age

Auf dem LXC als root einmalig den Schlüssel erzeugen. Nur den öffentlichen
Empfänger (`age1…`) weitergeben. Den privaten Schlüssel separat sichern.

```bash
apt-get update && apt-get install -y age
umask 077
test -e /etc/snom-config/vpn-users.agekey || age-keygen -o /etc/snom-config/vpn-users.agekey
age-keygen -y /etc/snom-config/vpn-users.agekey
```

Auf dem Verwaltungsrechner mit installiertem age den Platzhalter durch den
öffentlichen Empfänger ersetzen. Die Quelldatei bleibt außerhalb von Git.

```bash
age -r EMPFAENGER -o config/vpn/vpn-users.json.age /sicher/vpn-users.json
git add config/vpn/vpn-users.json.age
git commit -m "VPN-Benutzer aktualisieren"
git push
```

Den Ordner entsprechend der vorhandenen Schreibweise `Config` oder `config`
verwenden. Der optionale VPN-Sync entschlüsselt im temporären Verzeichnis des
LXC und überträgt die validierte JSON per FTPS. Auf dem Webhosting liegt die
Datei im Klartext und muss privat bleiben. Für bestehende Quellen wird auch
`vpn-users.json` direkt unterstützt. Beide Varianten gleichzeitig sind unzulässig.
Bei deaktiviertem VPN-Sync kann die JSON alternativ direkt per FTPS hinterlegt werden.

### Bestehende Installation aktualisieren

Im aktualisierten Server-Checkout als root ausführen. Die Freischaltung gilt
für alle unterstützten VPN-Dateien der konfigurierten Quelle. Vorher
gleichnamige Dateien sichern und die Quelle prüfen.

```bash
python3 ops/sync.py check-vpn
python3 ops/hosting.py --vpn-update
install -m 0644 ops/{hosting,snapshot,sync}.py /opt/snom-config-server/ops/
touch /etc/snom-config/sync-vpn
python3 /opt/snom-config-server/ops/sync.py force
```
