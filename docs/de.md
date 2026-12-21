# BIRCH

**AI Robotics Engineer**

Dein KI-Ingenieur, der Roboter einrichtet, Software entwickelt, Episoden aufzeichnet und Probleme löst.

[English](../README.md) · [22 Sekunden im Recorder](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-recorder.mp4) · [Tests und Grenzen](validation.md)

## Den Skill aus GitHub installieren

**Du fängst neu an.** Lade das [Projektpaket](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-project-1.2.0.zip) herunter, entpacke es in einen neuen Ordner und öffne `birch-project` in Codex oder Claude Code. Es enthält den Skill und je eine kurze Projektanweisung für [Codex](https://developers.openai.com/codex/guides/agents-md/) und [Claude Code](https://code.claude.com/docs/en/memory). So kann der Agent BIRCH bei Robotikaufgaben direkt verwenden. Vorhandene Projektanweisungen solltest du beibehalten.

**Du arbeitest in einem bestehenden Projekt.** Öffne das Git-Repository und wähle den passenden Befehl für die [GitHub CLI](https://cli.github.com/manual/gh_skill_install).

```sh
# Codex
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent codex --scope project

# Claude Code
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent claude-code --scope project
```

Für weitere Agenten nutze den passenden Wert für `--agent` oder entpacke den Ordner `birch-robotics-engineer` aus dem [Skill-Paket](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-robotics-engineer-skill-1.2.0.zip) in das Skill-Verzeichnis deines Agenten. Prüfe [SKILL.md](../skills/birch-robotics-engineer/SKILL.md) und öffne eine neue Sitzung. Dein Agent stellt das Modell und die erlaubten Zugänge bereit. Die Skripte laufen mit Python ab 3.11. Für Aufnahmen und Inferenz gibt es ein [optionales lokales Programm](../skills/birch-robotics-engineer/references/setup.md).

Falls der bisherige Skill `birch` installiert ist, sichere eigene Änderungen und deaktiviere diese Kopie vor der nächsten Sitzung. Der lokale Befehl heißt weiterhin `birch`.

## Ein vollständiges Projekt ohne Hardware

> Bring dem simulierten Fetch-Arm in FetchPickAndPlace-v4 auf diesem Laptop aus selbst aufgezeichneten Demonstrationen bei, einen Würfel anzuheben und ins Ziel zu bringen, behebe auftretende Fehler und zeig mir an neuen Starts, dass das exportierte ONNX-Modell ohne Trainingspakete funktioniert.

In einer frischen Sitzung nutzte Codex 98 Demonstrationen für das Lernen. In zwei weiteren Starts lag der Würfel bereits im Ziel. Das exportierte Modell ist 5.885 Byte groß. Bei 50 weiteren Starts gelangte der Würfel 50-mal ins Ziel. Mit Nullaktionen gelang das nie. Die Aufgabe prüft die Position des Würfels. Ein anschließendes Loslassen ist nicht gefordert. Codex schaffte die Aufgabe auch ohne BIRCH. [Vergleich und Grenzen](validation.md#assistant-behavior)

## Einfach anfangen

> BIRCH, ich habe meinen ersten Roboter gekauft. Hilf mir beim Anschließen. Ich habe die Lieferunterlagen und Fotos der Typenschilder.

BIRCH liest zuerst die freigegebenen Unterlagen und fragt gezielt nach fehlenden Angaben, zum Beispiel zur Steuerbox. Lass einen neuen, ungeprüften Roboter ausgeschaltet. Die Inbetriebnahme, Arbeiten an der Versorgung, Schutzfunktionen und reale Bewegungen gehören in die Verantwortung der qualifizierten Personen vor Ort. BIRCH dokumentiert offene Prüfungen und führt keine Roboterbewegungen aus.

> BIRCH, ich möchte einen Steckverbinder durch Vormachen einlernen. Prüfe vor der ersten Serie, ob meine Kameras, Greiferrückmeldung und Roboterzeiten dafür ausreichen.

BIRCH prüft den Zeitbezug vor der Serie. Es kann auch verschiedene Uhren mit nachgewiesener Zuordnung vergleichen. Fehlt der Nachweis, kannst du mit der lokalen Software eine Diagnose aufnehmen. Sie bleibt vom Training ausgeschlossen. Bei bereits gespeicherten Daten kann eine neue Messung die Uhrensynchronisation der früheren Sitzung nicht belegen.

Auch die Gegenrichtung ist wichtig. Ein alter Test belegt die aktuelle Sitzung nicht. BIRCH prüft, ob der Zeitnachweis für die geplante Serie reicht und wie stark die Uhren bis dahin auseinanderlaufen könnten. Für einen Praxistest ohne Hardware gibt es ein [Beispiel mit drei Referenzimpulsen](recording.md#check-the-timestamps).

## Wer wählt MuJoCo, Isaac oder LeRobot aus?

Du kannst mit deiner Aufgabe anfangen. BIRCH prüft das bestehende Projekt und empfiehlt eine Kombination. Du kannst jede Auswahl ändern, bei deiner jetzigen Lösung bleiben oder auf Simulation verzichten. Die Entscheidung über den Rechner bleibt getrennt. Bei einer konkreten Störung beginnt BIRCH direkt mit der Diagnose.

- **Für einen ersten Versuch ohne Labor** kann BIRCH ein kleines MuJoCo-Beispiel lokal ausführen. Für ein mobiles ROS-Projekt kommt auch Gazebo infrage.
- **Für synthetische Kamerabilder** prüft BIRCH die Anforderungen von Isaac Sim. Für viele parallele Lernumgebungen prüft es Isaac Lab, Version und Physik-Backend.
- **Für vorhandene Demonstrationen** kann BIRCH LeRobot einsetzen und ohne Simulation trainieren. Für eine Kombination mit einem Simulator prüft es die Übergabe von Beobachtungen und Aktionen.

Im Chat reicht die Aufgabenbeschreibung. Wer ein Terminal bevorzugt, kann nach der Installation des lokalen Programms `birch setup --guided --lang de` verwenden. Mit `--probe` prüft das Programm bei installiertem MuJoCo oder Newton einen freien Fall und bei LeRobot die Verarbeitung einer Testbeobachtung. Mit `--project PROJEKTORDNER --save` speicherst du die Auswahl in einer vorhandenen BIRCH-Projektakte. Diese Auswahl erteilt keine Betriebs- oder Kostenfreigabe. [Entscheidungsgrundlagen](decisions.md)

## Vier typische Aufträge

| Deine Anfrage | Was BIRCH konkret prüft |
| --- | --- |
| „Greife Teil X von Y.“ | Der Agent liest den Auftrag als Text oder Diktat des jeweiligen Hosts. Er prüft Objekt, Quelle und Aktualität der Szene. Gibt es zwei passende Teile, fragt er nach. [Übung in MuJoCo](../skills/birch-robotics-engineer/references/requests.md) |
| „Lerne die Aufgabe und prüfe die Policy auf meinem Edge-PC.“ | Originalaufnahmen gruppieren, lokal trainieren, ein geeignetes ACT-Modell exportieren und die Ausgaben auf denselben Eingaben vergleichen. Den Aufgabenerfolg separat testen. [Ablauf mit LeRobot und ONNX](edge.md) |
| „Ich habe bereits bei Hugging Face trainiert.“ | Modell, Version, Prozessoren und Rechte prüfen. Bei einem geeigneten lokalen ACT-Checkpoint kann BIRCH direkt mit der Inferenz beginnen. Bei einem Datensatz beginnt es mit der Datenprüfung |
| „Mein Rechner ist zu schwach.“ | Lokale Möglichkeiten und bei Freigabe den Zugang zu RunPod, NVIDIA Brev oder Hugging Face Jobs prüfen. Anmeldung erfolgt beim Anbieter. BIRCH prüft Kostenannahmen und Abschaltung. Die mitgelieferten Prüfwerkzeuge starten keinen kostenpflichtigen Auftrag. [Details](../skills/birch-robotics-engineer/references/compute.md) |

### Drei einzeln installierbare Spezialisten

Ersetze im Installationsbefehl `birch-robotics-engineer@v1.2.0` durch `robot-check@v1.2.0`, `robot-task-verification@v1.2.0` oder `robot-policy-deployment@v1.2.0`. Du kannst dieselben Prüfungen über BIRCH mit lokalem Programm verwenden.

- [Robot Check](../skills/robot-check) prüft, welche Funktion nach einem Umbau ihre Eingaben noch erhält.
- [Robot Task Verification](../skills/robot-task-verification) vergleicht Erfolgsmeldungen mit unabhängigen Messungen.
- [Robot Policy Deployment](../skills/robot-policy-deployment) prüft Modellausgaben und Laufzeiten beim Rechnerwechsel.

Das [Aufgabenverzeichnis](../store/) enthält konkrete Beispiele wie Einstecken, Andocken und Umsetzen. Weitere Werkzeuge lassen sich über den [Skill-Katalog](../skills/birch-robotics-engineer/references/skills.md) suchen.

## Den Recorder ohne Labor ausprobieren

Mit Git und [uv](https://docs.astral.sh/uv/) startet dieser Befehl die lokale Anwendung auf Deutsch. Beim ersten Start lädt uv das Paket und seine Abhängigkeiten.

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.2.0 birch demo --lang de
```

1. Wähle **Aufnahme starten**. Nach 9,5 Sekunden endet der simulierte Transfer.
2. Prüfe die Signale und wähle **Episode speichern**.
3. Ziehe in **Episoden** am Zeitregler. Vergleiche Kamerabilder, Gelenke und Greifer.
4. Unter **Abdeckung** siehst du, welche Varianten fehlen. Eine wiederholte Wiedergabe liefert keine unabhängige zweite Demonstration.

Oben links kannst du deinen Projektnamen und dein Logo setzen. Die Daten der Demo liegen standardmäßig im eigenen Benutzerverzeichnis unter `.birch/simulation`. Beende den Dienst im Terminal mit Strg+C. Der Sitzungslink ist privat.

## Ein vollständiger Lernversuch

Unter macOS oder Linux in einem frischen Arbeitsordner ausführen. Die Simulation läuft lokal auf der CPU.

```sh
git clone --branch v1.2.0 --depth 1 https://github.com/Exokern/birch.git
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

[Projektakte](../skills/birch-robotics-engineer/references/evidence.md) · [Technische Prüfungen](engineering.md) · [Datenaufnahme und ROS 2](recording.md) · [Training](learning.md) · [Apache-2.0](../LICENSE)

<sub>Herausgegeben von EXOKERN</sub>
