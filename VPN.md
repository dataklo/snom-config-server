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
2. Beide VPN-Endpunkte verwenden HTTPS ohne HTTP-Passwort. Für diese beiden
   PHP-Dateien darf auch der Hoster keine Basic Auth erzwingen. Den Schutz
   der übrigen Dateien beibehalten. Die XML ist öffentlich und verrät bei
   bekannter MAC den Provisionierungsstatus. Der Download benötigt pro Gerät
   eine Datei `config/vpn/pass/00041393D982.ip` mit genau einer festen
   öffentlichen IPv4- oder IPv6-Adresse des Telefonanschlusses. Diese Datei
   separat per FTPS hinterlegen. Der Git-Sync verwaltet sie nicht.
   PHP benötigt HTTPS=on und die echte Clientadresse in REMOTE_ADDR.
   Nur für vertrauenswürdige, dedizierte Anschlüsse verwenden. Alle Nutzer
   derselben Ausgangs-IP können mit bekannter MAC das Paket abrufen.
   Keine geteilten Provider-Adressen oder Proxy-Adressen freigeben.
   Bei Adresswechsel die alte Freigabe umgehend entfernen.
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
VPN-Benutzernamen, dann das VPN-Passwort. MAC großschreiben. IP-Freigabe
wie oben einrichten. In sipgate zu den vorhandenen `<setting-files>` hinzufügen:

```xml
<file url="https://snom.dataklo.de/vpn-settings.php?token={mac}"/>
```

Prüfen, ob sipgate bzw. die Firmware den Platzhalter in dieser Datei ersetzt.
Andernfalls pro Telefon die konkrete MAC einsetzen. Ein unersetzter Platzhalter ergibt HTTP 400.
Ohne passende IP-Freigabe liefert der TAR-Abruf 403. Bei fehlender Passwortdatei
liefert der XML-Abruf 404, bei unvollständigem Paket 503. Private Pfade müssen
über HTTP auch weiterhin gesperrt sein.

## Aktualisierung und Diagnose

Die XML enthält immer vpn_on. Bis zum ersten abgeschlossenen TAR-Versand
enthält sie auch vpn_tarball_url. Die sechs Dateien im unkomprimierten TAR
liegen direkt auf oberster Ebene, die Zugangsdaten heißen pass.txt.
Der Server erstellt das TAR ausschließlich im RAM. In `state/MAC` speichert
er einen privaten SHA-256-Fingerabdruck der Paketdaten. Bei Änderungen
erscheint die URL beim nächsten Abruf wieder (normalerweise nach 600 Sekunden).
Der direkte freigegebene Download bleibt jederzeit wiederholbar.

Bei erkannten Abbrüchen und Serverfehlern wird keine neue Version bestätigt.
HTTP kann die Installation am Telefon nicht bestätigen. Daher wird das Paket
spätestens nach 24 Stunden beim nächsten XML-Abruf erneut angeboten, auch
wenn es unverändert ist. Nach Werksreset, unbemerktem Übertragungsfehler
oder für sofortige Neuprovisionierung gezielt die Datei `state/MAC` auf dem
Hoster löschen und die Provisionierung am Telefon auslösen. Ein manueller
TAR-Test zählt ebenfalls als Versand. Keine TAR-Dateien in Diagnoseprotokolle
oder Tickets übernehmen.

Vor dem Rollout mit einem Testgerät die UDM-Verbindung, Zugriff aus dem
Managementnetz und den lokalen SIP/RTP-Weg bei aktivem Tunnel prüfen.
Die automatisierten Tests simulieren HTTPS und Webserver-Authentifizierung.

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
