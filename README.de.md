# GoldenBrain

[English](README.md) · [Français](README.fr.md) · Deutsch · [Español](README.es.md)

GoldenBrain ist eine App, die auf Ihrem Computer läuft: Sie übertragen Aufgaben an KI-Assistenten und verfolgen alle auf einem Bildschirm. Jede Aufgabe ist eine Markdown-Notiz in Ihrem Vault (ein einfacher Notizordner, mit oder ohne Obsidian), und ihre Ausführung ist eine gewöhnliche Konversation eines KI-Assistenten, den Sie schon im Terminal nutzen — Claude Code, Codex, OpenCode, GitHub Copilot CLI oder Antigravity —, die Sie jederzeit fortsetzen können. GoldenBrain ordnet ein, reiht ein, überwacht und verknüpft diese Konversationen; der Agent liefert eine kurze Ergebniskarte in die Notiz, und Sie bestätigen.

![Aufgabenbaum als Kaskade, mit Status, Live-Aktivität und Engine](docs/captures/arbre-de.png)

![Eine Aufgabe: Konversation mit dem Agenten und persönliche Notizen nebeneinander](docs/captures/tache-de.png)

![In Arbeit: was jeder Agent tut, seine Unteragenten und sein Fortschritt](docs/captures/travaux-de.png)

![Zweites Gehirn: Notizen und Aufgaben als Graph verknüpft](docs/captures/graphe-de.png)

[▶ Demo-Video (etwa 40 s)](docs/captures/demo-de.webm)

Die Konfigurationsschlüssel sind auf Englisch (die früheren französischen Schlüssel werden weiter gelesen, und `config.toml` wird beim ersten Start migriert); Code-Bezeichner und Entwurfsdokumente bleiben vorerst auf Französisch. Dieses README, die Beitragsrichtlinie und die Sicherheitsrichtlinie gibt es in vier Sprachen. Bildschirmfotos und Video stammen aus einem fiktiven Demo-Vault (`python scripts/captures.py`).

## Schnellinstallation

**Mit einem Klick — ohne Terminal, ohne Python-Installation**

- **Windows**: `GoldenBrain-installation.exe` unter [Releases](https://github.com/Greal-dev/goldenbrain/releases) herunterladen und doppelklicken; GoldenBrain öffnet sich am Ende, danach über das Startmenü.
- **Debian, Ubuntu**: `goldenbrain_<version>_amd64.deb` herunterladen und doppelklicken (oder `sudo apt install ./goldenbrain_*.deb`); GoldenBrain steht im Anwendungsmenü.
- **macOS und andere Linux-Systeme**: ein Befehl zum Einfügen ins Terminal (Git erforderlich):
  `curl -fsSL https://github.com/Greal-dev/goldenbrain/raw/main/installation/installer.sh | bash`
  Auf dem Mac ohne Terminal: `GoldenBrain-macos-arm64.zip` (Intel: `x86_64`) in „Programme“ ziehen; erster Start per Rechtsklick → Öffnen (App nicht signiert).

Python und seine Komponenten sind enthalten; jeder Start öffnet GoldenBrain im Browser, Ein-Klick-Updates funktionieren weiter. Danach brauchen Sie einen Vault (ein leerer Ordner genügt) und einen angemeldeten KI-Assistenten (Tabelle unten). Details: [Anleitung, « Mit einem Klick »](docs/GUIDE.de.md#en-un-clic).

**Aus dem Quellcode (Entwickler)**

Voraussetzungen: Git, Python 3.12 oder neuer, ein Markdown-Vault (standardmäßig `~/Documents/Vault`; ein leerer Ordner genügt) und mindestens ein installierter **und angemeldeter** Agenten-Harness (Tabelle unten).

**Linux und macOS**

```bash
git clone https://github.com/Greal-dev/goldenbrain.git goldenbrain && cd goldenbrain
python3 -m venv .venv
.venv/bin/pip install ".[test]"
echo "$PWD/.venv/bin/python" > python.local
./lancer.sh
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/Greal-dev/goldenbrain.git goldenbrain; cd goldenbrain
py -3.12 -m venv .venv
.venv\Scripts\pip install ".[test]"
Set-Content python.local "$PWD\.venv\Scripts\python.exe" -Encoding ascii
.\lancer.cmd
```

Öffnen Sie dann http://127.0.0.1:8300 (bleiben Sie bei dieser Adresse: `localhost` antwortet auch, aber der Browser führt getrennte Daten je Adresse; `lancer.cmd` öffnet sie für Sie). Der erste Start legt `config.toml` an, die nur Ihre Abweichungen enthält; alles andere kommt aus `config.exemple.toml`. Anderer Vault: in `config.toml` `[vault]`, dann `root = "~/pfad/zum/vault"`. Anderer Port: `[server]`, dann `port = 8301`. Der erste Start öffnet „Ihr zweites Gehirn einrichten“: Wählen Sie den Vault-Ordner in der Oberfläche (ein vorhandener Obsidian-Vault wird an Ort und Stelle übernommen), ohne eine Datei zu bearbeiten.

| KI-Assistent | Installation (die App kann sie übernehmen) | Anmeldung |
|---|---|---|
| Claude Code | `curl -fsSL https://claude.ai/install.sh \| bash` (macOS, Linux) · `irm https://claude.ai/install.ps1 \| iex` (Windows) | `claude`, dann `/login` |
| Codex | `npm install -g @openai/codex` | `codex login` |
| GitHub Copilot CLI | `npm install -g @github/copilot` | `copilot login` |
| OpenCode | `npm install -g opencode-ai` | siehe seine Dokumentation |
| Antigravity (`agy`) | siehe seine Dokumentation | in der Anwendung |

Das vollständige Handbuch — erste Schritte, jeder Bildschirm, Fehlerbehebung, Start bei der Anmeldung mit systemd — ist [`docs/GUIDE.de.md`](docs/GUIDE.de.md), auch in der Anwendung (Schaltfläche « ? ») und über `python orch.py guide`.

## Wichtigste Funktionen

- **Aufgaben an KI-Assistenten übertragen**: « Nouvelle tâche » (Neue Aufgabe), ein Titel; sie startet von selbst, außer Sie haken « Garder pour moi (sans IA) » (Für mich behalten, ohne KI) an. Assistent und Modell werden pro Aufgabe gewählt; Warteschlange, Prioritäten, Voraussetzungen und eine Obergrenze gleichzeitiger Agenten (fest oder nach freiem Arbeitsspeicher).
- **Bereiche Konversation und Notizen**: Die Aufgabe zeigt die Live-Konversation des Agenten neben Ihren datierten Notizen, die der Agent liest, aber nie schreibt. « Interface native du harnais » öffnet dieselbe Konversation erneut in einem Terminal.
- **Ich / KI**: Ein Schalter im Kopf der Aufgabe sagt, wer sie führt. « Moi » (Ich): kein Agent arbeitet daran; « IA » (KI): « Confier la suite » (Übergeben) gibt sie mit Ihren Notizen als Kontext zurück.
- **Zweites Gehirn und Graph**: den ganzen Vault durchsuchen, durchblättern und bearbeiten; Rückverweise, unverknüpfte Erwähnungen, lokaler und globaler Graph von Notizen, Aufgaben und Projekten. Ein Gärtner-Agent schlägt Verschiebungen und Verknüpfungen vor; nichts ändert sich ohne Ihren Klick.
- **Entscheidungen**: ein Bildschirm für alles, was auf Sie wartet — zu bestätigende Aufgaben, Fragen der Agenten, Strukturvorschläge.
- **Telegram**: Senden Sie Text, Foto oder Sprachnachricht an Ihren Bot; daraus wird eine an der richtigen Stelle abgelegte Aufgabe, und der Bot kann Ihnen Fragen stellen.
- **Telefon und andere PCs**: nur über ein privates Tailscale-Netz erreicht ein per QR-Code gekoppeltes Telefon die Oberfläche; andere PCs können Agenten für den Hauptrechner ausführen.
- **Routinen**: eine Anweisung, die ein Agent nach Zeitplan ausführt (« jeden Tag 08:00 », cron), mit Verlauf, Pause und Nachholen.
- **Automatische Aktualisierung**: Aktualisierung mit einem Klick, die `main` von [github.com/Greal-dev/goldenbrain](https://github.com/Greal-dev/goldenbrain) folgt (nur Fast-Forward, nie ein Merge), wahlweise automatisch, mit Rücksetzung bei Fehlschlag.

## Was erprobt ist, was noch nicht

**Stabil**: täglich unter Windows oder Linux (Debian) im Einsatz und durch automatische Tests abgedeckt. **Experimentell**: ausgeliefert und getestet, aber noch nicht im echten Einsatz erprobt oder von einem Drittdienst abhängig; es kann sich ändern oder ausfallen.

| Funktion | In einem Satz | Status | Hinweis |
|---|---|---|---|
| Aufgaben an einen KI-Assistenten übergeben | Sie beschreiben eine Arbeit, ein KI-Assistent führt sie aus und berichtet Ihnen. | Stabil | Claude Code, Codex, OpenCode, Antigravity; Windows und Linux |
| Copilot CLI | Dieselbe Arbeit, an GitHub Copilot übergeben. | Experimentell | Nie mit einem echten Abonnement ausprobiert |
| Zweites Gehirn, Notizen und Graph | Ihre Notizen durchsuchen, verknüpfen und als Graph darstellen. | Stabil | Ein bestehender Obsidian-Vault wird an Ort und Stelle übernommen |
| Entscheidungen | Ein einziger Bildschirm für alles, was auf Ihre Zustimmung wartet. | Stabil | |
| Routinen | Eine Anweisung, die ein Assistent nach Zeitplan ausführt. | Stabil | |
| Telegram | Ein Foto, Text oder eine Sprachnotiz an Ihren Bot wird zur Aufgabe. | Stabil | Sie müssen Ihren eigenen Telegram-Bot anlegen |
| E-Mail (Gmail, Microsoft 365) | Ihre Post aus der Anwendung lesen und sortieren. | Experimentell | Hängt von einem Drittkonto ab; im Einsatz wenig erprobt |
| Telefon und Hilfsrechner | Die Oberfläche vom Telefon aus erreichen oder einen anderen PC arbeiten lassen. | Experimentell | Nur über ein privates Tailscale-Netz |
| Update mit einem Klick | Aktualisieren, ohne den Code anzufassen, mit Rückkehr zum Vorzustand bei Fehlern. | Stabil | Das automatische Update ist standardmäßig aus |
| Installation mit einem Klick | Ein Installationsprogramm, das Python und seine Komponenten mitbringt. | Stabil | Windows (.exe) und Debian/Ubuntu (.deb) |
| Installation unter macOS | Dasselbe Installationsprogramm für macOS. | Experimentell | Gebaut, aber nie ausprobiert; unsignierte Zip-Datei |
| Oberfläche in vier Sprachen | Französisch, Englisch, Deutsch, Spanisch. | Stabil | Einstellungen und Entwurfsdokumente bleiben auf Französisch |

## GoldenBrain von einem Agenten aus steuern

Jeder KI-Assistent für die Kommandozeile (Claude Code, Codex, OpenCode…) kann GoldenBrain über `python orch.py` oder die lokale REST-API steuern. Lesen Sie [`AGENTS.md`](AGENTS.md) und den Abschnitt « Pour un agent IA » des Handbuchs: Befehle, Routen, Regeln und durchgängige Beispiele.

## Bekannte Grenzen

- Standardmäßig arbeiten die Agenten **ohne Rückfrage** (`--dangerously-skip-permissions` für Claude Code und Antigravity, `--dangerously-bypass-approvals-and-sandbox` für Codex, `--auto` für OpenCode, `--allow-all-tools --no-ask-user` Copilot), ab Ihrem Benutzerordner, sofern die Aufgabe keinen anderen nennt: Ein Agent kann Ihre Dateien lesen, ändern oder löschen. Probieren Sie es zuerst mit einer harmlosen Anweisung und lesen Sie [SECURITY.md](SECURITY.md), bevor Sie echte Arbeit übertragen; die Argumente stehen in `config.exemple.toml`.
- Ein Benutzer, ein Arbeitsplatz: Der Server lauscht auf `127.0.0.1` ohne Authentifizierung. Setzen Sie ihn nie dem Internet aus; Fernzugriff nur über Tailscale.
- Oberfläche auf Französisch, Englisch, Deutsch und Spanisch; Konfigurationsschlüssel sind auf Englisch; Code-Bezeichner und Entwurfsdokumente bleiben vorerst auf Französisch.
- Windows und Linux (Debian) werden täglich genutzt; macOS sollte funktionieren, wurde aber nicht erprobt.
- Ein KI-Assistent muss von Ihnen mit eigenem Abonnement oder Schlüssel angemeldet sein: GoldenBrain kann die Installation anbieten, meldet sich aber nie an und zahlt nie für Sie. Für die `npm`-Assistenten wird Node.js benötigt. Der Copilot-CLI-Adapter wurde noch nicht mit einem echten Abonnement erprobt.
- Die Oberflächentests (Playwright) gehören nicht zu `python scripts/check.py`; sie laufen lokal mit `python scripts/check_ui.py`.
- GoldenBrain behält Ihre Daten auf dem Rechner. Es kontaktiert nur GitHub (Updates prüfen und einmal einen Stern anbieten) sowie Telegram oder Microsoft 365, wenn Sie sie aktivieren; die von Ihnen gestarteten Assistenten sprechen mit ihren eigenen Anbietern.

## Für Entwickler

`CLAUDE.md` (Sitzungsvertrag), `docs/ARCHITECTURE.md` (Module, Invarianten `INV-*`), `docs/CODE_MAP.md`, [`CONTRIBUTING.de.md`](CONTRIBUTING.de.md). Prüfung: `python scripts/check.py`; Oberfläche: `python scripts/check_ui.py`.

## Lizenz

GoldenBrain ist Open-Source-Software unter der [Apache License 2.0](LICENSE); siehe auch [NOTICE](NOTICE). Beiträge sind willkommen: siehe [CONTRIBUTING.de.md](CONTRIBUTING.de.md) und die [Roadmap](ROADMAP.de.md).
