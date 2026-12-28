# Sicherheit beim Betrieb

- Auf dem LXC benötigt der Sync ausgehendes HTTPS zu api.github.com und codeload.github.com
  sowie explizites FTPS einschließlich der passiven Datenverbindungen zum Hoster.
  Der öffentliche Bootstrap benötigt zusätzlich github.com. Es sind keine eingehenden Ports nötig.
- Nur das Verzeichnis www beim Hoster veröffentlichen. HTTPS und HTTP Basic Auth dort einrichten.
  Das Verzeichnis config enthält sensible Daten. PHP muss es lesen können.
- Einen Fine-grained Token mit Leserecht für die Inhalte genau eines GitHub-Repositories verwenden.
  Nur vertrauenswürdigen Personen Schreibzugriff auf Telefonprofile geben.
- /etc/snom-config/hosting.json und /etc/snom-config/source.json enthalten Zugangsdaten im Klartext.
  Nur root darf diese Dateien lesen (0600). Auch Sicherungen schützen. Für die Rotation den
  Installer erneut starten, FTPS beibehalten und die Quelle neu einrichten.
- Den alten Deploy Key und alte Token nach erfolgreichem Wechsel widerrufen, sofern keine
  anderen Dienste sie verwenden. Alte Zugangsdaten werden beim Umstieg nicht automatisch gelöscht.

Die TAR-Signatur ist kein Identitätsnachweis. Die XML liefert signierte Links anhand der MAC. Vor dem Einsatz mit echten Schlüsseln den Zugriff außerhalb von PHP absichern
(siehe [VPN.md](VPN.md)). Keine VPN-Geheimnisse in Git, im Webroot oder in Logs.
Der PHP-Prozess darf nur in `config/vpn/state` schreiben. Bei Verlust eines Geräts
dessen VPN-Zugang sperren und betroffene gemeinsame Schlüssel rotieren.
