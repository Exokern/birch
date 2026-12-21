# BIRCH

**AI Robotics Engineer**

Dein KI-Ingenieur, der Roboter einrichtet, Software entwickelt, Episoden aufzeichnet und Probleme löst.

[English](../README.md) · [22 Sekunden im Recorder](https://github.com/Exokern/birch/releases/download/v1.0.1/birch-recorder.mp4) · [Tests und Grenzen](validation.md)

## Den Skill aus GitHub installieren

Öffne einen Projektordner. Mit der [GitHub CLI](https://cli.github.com/manual/gh_skill_install) kannst du BIRCH für einen Agenten installieren, der Agent Skills unterstützt.

```sh
gh skill install Exokern/birch birch@v1.0.1 --agent github-copilot --scope project
```

Wähle mit `--agent` den gewünschten Host. Du kannst auch das [Skill-Paket](https://github.com/Exokern/birch/releases/download/v1.0.1/birch-skill-1.0.1.zip) laden und den Ordner `birch` in das Skill-Verzeichnis deines Agenten entpacken. Prüfe die Dateien und starte den Agenten bei Bedarf neu. Er stellt das Sprachmodell und die freigegebenen Zugänge bereit. Die beiden Skripte im Skill laufen mit Python ab 3.11.

## Einfach anfangen

> BIRCH, ich habe meinen ersten Roboter gekauft. Hilf mir beim Anschließen. Ich habe die Lieferunterlagen und Fotos der Typenschilder.

BIRCH liest zuerst die freigegebenen Unterlagen und fragt gezielt nach fehlenden Angaben, zum Beispiel zur Steuerbox. Lass einen neuen, ungeprüften Roboter ausgeschaltet. Die Inbetriebnahme, Arbeiten an der Versorgung, Schutzfunktionen und reale Bewegungen gehören in die Verantwortung der qualifizierten Personen vor Ort. BIRCH dokumentiert offene Prüfungen und führt keine Roboterbewegungen aus.

> BIRCH, ich möchte einen Steckverbinder durch Vormachen einlernen. Prüfe vor der ersten Serie, ob meine Kameras, Greiferrückmeldung und Roboterzeiten dafür ausreichen.

BIRCH prüft den Zeitbezug vor der Serie. Es kann auch verschiedene Uhren mit nachgewiesener Zuordnung vergleichen. Fehlt der Nachweis, kannst du mit der lokalen Software eine Diagnose aufnehmen. Sie bleibt vom Training ausgeschlossen. Bei bereits gespeicherten Daten kann eine neue Messung die Uhrensynchronisation der früheren Sitzung nicht belegen.

Auch die Gegenrichtung ist wichtig. Ein alter Test belegt die aktuelle Sitzung nicht. BIRCH prüft, ob der Zeitnachweis für die geplante Serie reicht und wie stark die Uhren bis dahin auseinanderlaufen könnten. Für einen Praxistest ohne Hardware gibt es ein [Beispiel mit drei Referenzimpulsen](recording.md#check-the-timestamps).

## Den Recorder ohne Labor ausprobieren

Mit Git und [uv](https://docs.astral.sh/uv/) startet dieser Befehl die lokale Anwendung auf Deutsch. Beim ersten Start lädt uv das Paket und seine Abhängigkeiten.

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.0.1 birch demo --lang de
```

1. Wähle **Aufnahme starten**. Nach 9,5 Sekunden endet der simulierte Transfer.
2. Prüfe die Signale und wähle **Episode speichern**.
3. Ziehe in **Episoden** am Zeitregler. Vergleiche Kamerabilder, Gelenke und Greifer.
4. Unter **Abdeckung** siehst du, welche Varianten fehlen. Eine wiederholte Wiedergabe liefert keine unabhängige zweite Demonstration.

Oben links kannst du deinen Projektnamen und dein Logo setzen. Die Daten der Demo liegen standardmäßig im eigenen Benutzerverzeichnis unter `.birch/simulation`. Beende den Dienst im Terminal mit Strg+C. Der Sitzungslink ist privat.

## Ein vollständiger Lernversuch

Unter macOS oder Linux in einem frischen Arbeitsordner ausführen. Die Simulation läuft lokal auf der CPU.

```sh
git clone --branch v1.0.1 --depth 1 https://github.com/Exokern/birch.git
cd birch
uv venv --python 3.13 .venv
uv pip install --python .venv ".[simulation]"
. .venv/bin/activate
birch practice ../versuch --lang de
birch practice ../versuch --verify
birch practice ../versuch --stress
```

Öffne `../versuch/REPORT.md`. Zwei von 20 Versuchen erreichten die Zielpose, obwohl das Werkstück falsch abgelegt wurde. Nur die 18 bestätigten Demonstrationen flossen ins Training ein. Bei acht neuen Startlagen waren die geometrische Lösung und die gelernte Bewegung gleich erfolgreich. Deshalb empfiehlt BIRCH in diesem Fall die vorhandene Lösung.

Die Gegenprobe verändert die angenommene Lage des Werkstücks. Bei einem Fehler von 6 mm in Y blieben in dieser Simulation beide Verfahren erfolglos. Nach einer Korrektur anhand separater Referenzpunkte gelangen jeweils wieder acht von acht Ablagen. Die Messung gilt für diese simulierte Zelle. [Versuch und Daten](learning.md)

## Ein eigenes Projekt fortsetzen

> BIRCH, lege für diese Anlage eine private Projektakte an. Halte die nachgewiesene Konfiguration, Versionen, Tests und offenen Fragen fest. Prüfe beim nächsten Aufruf zuerst, was sich geändert hat.

Gib dem Agenten bei späteren Aufrufen Zugriff auf denselben Projektordner. Die Akte bleibt auf deinem Rechner. Prüfe vor der Freigabe, welche Inhalte dein KI-Dienst überträgt. Persönliche Daten, Zugangsdaten und vertrauliche Aufnahmen gehören in keine öffentliche Fehlermeldung.

[Projektakte](../skills/birch/references/evidence.md) · [Technische Prüfungen](engineering.md) · [Datenaufnahme und ROS 2](recording.md) · [Training](learning.md) · [Apache-2.0](../LICENSE)

<sub>Herausgegeben von EXOKERN</sub>
