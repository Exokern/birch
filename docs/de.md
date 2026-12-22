# BIRCH · AI Robotics Engineer

[![Tests](https://github.com/Exokern/birch/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Exokern/birch/actions/workflows/tests.yml) [![Version](https://img.shields.io/github/v/release/Exokern/birch?label=version&color=477B95)](https://github.com/Exokern/birch/releases/latest) [![Lizenz: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-477B95)](../LICENSE)

**Gib deinem KI-Agenten einen Robotik-Ingenieur.** BIRCH hilft ihm herauszufinden, warum eine Roboteraufgabe scheitert, und prüft die Korrektur mit einer unabhängigen Messung. Dazu kommen Einrichten, Aufzeichnen, Trainieren und Ausliefern.

[Installieren](#installieren) · [Was du fragen kannst](#was-du-fragen-kannst) · [Was getestet wurde](#was-getestet-wurde) · [Ausführlicher](#ausführlicher) · [English](../README.md)

![Zwei simulierte Arme setzen denselben Stecker ab und erreichen beide ihr Ziel. Liegt die Position 6 mm daneben, sitzt der Stecker schief. Nach der Korrektur sitzt er richtig.](assets/hero.gif)

**Der Arm hat sein Ziel jedes Mal erreicht. Der Stecker saß kein einziges Mal.** In dieser Simulation liegt die Positionsschätzung 6 mm daneben, und 0 von 8 Steckern sitzen. Die Landmarken-Prüfung von BIRCH findet den Versatz anhand von Referenzpunkten. Nach der Korrektur sitzen mit demselben Modell 8 von 8. [Selbst ausprobieren](#ein-vollständiger-lernversuch), ein Roboter ist nicht nötig.

## Installieren

Claude Code

```text
/plugin install birch --marketplace Exokern/birch
```

Codex, Cursor und andere Agenten

```sh
npx skills add Exokern/birch
```

Feste Versionen, GitHub CLI und ZIP-Dateien stehen in der [Installationsanleitung](install.md) auf Englisch.

<details>
<summary>GitHub CLI, feste Version v1.2.0</summary>

```sh
# Codex
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent codex --scope project

# Claude Code
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent claude-code --scope project
```

</details>

## Was du fragen kannst

> Der Roboter meldet Erfolg, aber das Teil sitzt nicht in der Aufnahme. Finde heraus, warum.

> Ich habe meinen ersten Roboterarm ausgepackt. Hier sind die Fotos und die Packliste. Bestimme die Steuerung und plane die ersten Prüfungen.

> Meine Handgelenkkamera wurde getauscht. Zeig mir, welcher Eingang ausgefallen ist.

> Trainiere eine Policy aus meinen Aufnahmen und prüfe das exportierte Modell an neuen Starts.

Weitere Einstiege stehen unter [Ausführlicher](#ausführlicher) und im [Guide](guide.md) auf Englisch.

## Was enthalten ist

| Skill | Welche Frage er beantwortet |
| --- | --- |
| [birch-robotics-engineer](../skills/birch-robotics-engineer) | Wo fange ich an, und was kommt danach? |
| [robot-check](../skills/robot-check) | Welche Funktion hat nach einem Umbau einen Eingang verloren? |
| [robot-task-verification](../skills/robot-task-verification) | Ist die Aufgabe gelungen, oder sagt das nur die Steuerung? |
| [robot-policy-deployment](../skills/robot-policy-deployment) | Liefert das umgewandelte Modell noch dieselben Aktionen, und das rechtzeitig? |

**Use the best. Connect what exists. Build what's missing.** BIRCH geht von deinem Projekt aus und vergleicht vorhandene Werkzeuge, ohne unsere zu bevorzugen. Etwas Neues baut es erst, wenn nichts passt.

Ein optionales Programm zeichnet Roboterdaten auf deinem eigenen Rechner auf und spielt sie ab. Mit [uv](https://docs.astral.sh/uv/) öffnet dieser Befehl eine simulierte Sitzung auf Deutsch.

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.2.0 birch demo --lang de
```

[![Der lokale Recorder mit zwei simulierten Kameras und Zustandsverläufen](recorder.png)](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-recorder.mp4)

## Was getestet wurde

| Prüfung | Ergebnis | Grundlage |
| --- | --- | --- |
| [Stecker umsetzen, Position 6 mm daneben](evidence/recovery.json) | 0 von 8, nach der Korrektur 8 von 8 | Simulation |
| [Greifen und Ablegen mit exportiertem Modell, neue Starts](#ein-vollständiges-projekt-ohne-hardware) | 50 von 50, mit Nullaktionen 0 von 50 | Simulation |
| [Umgewandeltes ACT-Modell gegen das Original](validation.md#training-and-edge-replay) | Sieben Abweichungen in 161.100 vorhergesagten Schritten, nach einer Laufzeiteinstellung keine | Wiedergabe simulierter Aufnahmen |

Ein echter Roboter wurde noch nicht getestet. [Alle Ergebnisse, auch die gescheiterten](validation.md)

**Grenzen im Betrieb.** Das lokale Programm liest Beobachtungen. Es bietet keine Schnittstelle, um einen echten Roboter zu bewegen, in Betrieb zu nehmen, Schutzfunktionen zu ändern oder etwas auf Hardware auszuliefern. Diese Schritte muss die verantwortliche Fachperson vor Ort beurteilen. Hardwarekompatibilität und Leistung am echten Gerät sind nicht nachgewiesen. Lokale Dateien können sensible Bilder und Kennungen enthalten. Prüfe vor der Freigabe, was dein KI-Dienst überträgt. [Sicherheit und Umgang mit Daten](../SECURITY.md)

## Ausführlicher

### Ein vollständiges Projekt ohne Hardware

> Bring dem simulierten Fetch-Arm in FetchPickAndPlace-v4 auf diesem Laptop aus selbst aufgezeichneten Demonstrationen bei, einen Würfel anzuheben und ins Ziel zu bringen, behebe auftretende Fehler und zeig mir an neuen Starts, dass das exportierte ONNX-Modell ohne Trainingspakete funktioniert.

In einer frischen Sitzung nutzte Codex 98 Demonstrationen für das Lernen. In zwei weiteren Starts lag der Würfel bereits im Ziel. Das exportierte Modell ist 5.885 Byte groß. Bei 50 weiteren Starts gelangte der Würfel 50-mal ins Ziel. Mit Nullaktionen gelang das nie. Die Aufgabe prüft die Position des Würfels. Ein anschließendes Loslassen ist nicht gefordert. Codex schaffte die Aufgabe auch ohne BIRCH. [Vergleich und Grenzen](validation.md#assistant-behavior)

### Der erste eigene Roboter

> BIRCH, ich habe meinen ersten Roboter gekauft. Hilf mir beim Anschließen. Ich habe die Lieferunterlagen und Fotos der Typenschilder.

BIRCH liest zuerst die freigegebenen Unterlagen und fragt gezielt nach fehlenden Angaben, zum Beispiel zur Steuerbox. Lass einen neuen, ungeprüften Roboter ausgeschaltet. Die Inbetriebnahme, Arbeiten an der Versorgung, Schutzfunktionen und reale Bewegungen gehören in die Verantwortung der qualifizierten Personen vor Ort. BIRCH dokumentiert offene Prüfungen und führt keine Roboterbewegungen aus.

### Eine Aufgabe durch Vormachen einlernen

> BIRCH, ich möchte einen Steckverbinder durch Vormachen einlernen. Prüfe vor der ersten Serie, ob meine Kameras, Greiferrückmeldung und Roboterzeiten dafür ausreichen.

BIRCH prüft den Zeitbezug vor der Serie. Es kann auch verschiedene Uhren mit nachgewiesener Zuordnung vergleichen. Fehlt der Nachweis, kannst du mit der lokalen Software eine Diagnose aufnehmen. Sie bleibt vom Training ausgeschlossen. Bei bereits gespeicherten Daten kann eine neue Messung die Uhrensynchronisation der früheren Sitzung nicht belegen.

Auch die Gegenrichtung ist wichtig. Ein alter Test belegt die aktuelle Sitzung nicht. BIRCH prüft, ob der Zeitnachweis für die geplante Serie reicht und wie stark die Uhren bis dahin auseinanderlaufen könnten. Für einen Praxistest ohne Hardware gibt es ein [Beispiel mit drei Referenzimpulsen](recording.md#check-the-timestamps).

### Wer wählt MuJoCo, Isaac oder LeRobot aus?

Du kannst mit deiner Aufgabe anfangen. BIRCH prüft das bestehende Projekt und empfiehlt eine Kombination. Du kannst jede Auswahl ändern, bei deiner jetzigen Lösung bleiben oder auf Simulation verzichten. Die Entscheidung über den Rechner bleibt getrennt. Bei einer konkreten Störung beginnt BIRCH direkt mit der Diagnose.

- **Für einen ersten Versuch ohne Labor** kann BIRCH ein kleines MuJoCo-Beispiel lokal ausführen. Für ein mobiles ROS-Projekt kommt auch Gazebo infrage.
- **Für synthetische Kamerabilder** prüft BIRCH die Anforderungen von Isaac Sim. Für viele parallele Lernumgebungen prüft es Isaac Lab, Version und Physik-Backend.
- **Für vorhandene Demonstrationen** kann BIRCH LeRobot einsetzen und ohne Simulation trainieren. Für eine Kombination mit einem Simulator prüft es die Übergabe von Beobachtungen und Aktionen.

Im Chat reicht die Aufgabenbeschreibung. Wer ein Terminal bevorzugt, kann nach der Installation des lokalen Programms `birch setup --guided --lang de` verwenden. Mit `--probe` prüft das Programm bei installiertem MuJoCo oder Newton einen freien Fall und bei LeRobot die Verarbeitung einer Testbeobachtung. Mit `--project PROJEKTORDNER --save` speicherst du die Auswahl in einer vorhandenen BIRCH-Projektakte. Diese Auswahl erteilt keine Betriebs- oder Kostenfreigabe. [Entscheidungsgrundlagen](decisions.md)

### Vier typische Aufträge

| Deine Anfrage | Was BIRCH konkret prüft |
| --- | --- |
| „Greife Teil X von Y.“ | Der Agent liest den Auftrag als Text oder Diktat des jeweiligen Hosts. Er prüft Objekt, Quelle und Aktualität der Szene. Gibt es zwei passende Teile, fragt er nach. [Übung in MuJoCo](../skills/birch-robotics-engineer/references/requests.md) |
| „Lerne die Aufgabe und prüfe die Policy auf meinem Edge-PC.“ | Originalaufnahmen gruppieren, lokal trainieren, ein geeignetes ACT-Modell exportieren und die Ausgaben auf denselben Eingaben vergleichen. Den Aufgabenerfolg separat testen. [Ablauf mit LeRobot und ONNX](edge.md) |
| „Ich habe bereits bei Hugging Face trainiert.“ | Modell, Version, Prozessoren und Rechte prüfen. Bei einem geeigneten lokalen ACT-Checkpoint kann BIRCH direkt mit der Inferenz beginnen. Bei einem Datensatz beginnt es mit der Datenprüfung |
| „Mein Rechner ist zu schwach.“ | Lokale Möglichkeiten und bei Freigabe den Zugang zu RunPod, NVIDIA Brev oder Hugging Face Jobs prüfen. Anmeldung erfolgt beim Anbieter. BIRCH prüft Kostenannahmen und Abschaltung. Die mitgelieferten Prüfwerkzeuge starten keinen kostenpflichtigen Auftrag. [Details](../skills/birch-robotics-engineer/references/compute.md) |

Das [Aufgabenverzeichnis](../store/) enthält konkrete Beispiele wie Einstecken, Andocken und Umsetzen. Weitere Werkzeuge lassen sich über den [Skill-Katalog](../skills/birch-robotics-engineer/references/skills.md) suchen.

### Den Recorder ohne Labor ausprobieren

Der Befehl unter [Was enthalten ist](#was-enthalten-ist) startet die lokale Anwendung auf Deutsch. Er braucht Git und [uv](https://docs.astral.sh/uv/). Beim ersten Start lädt uv das Paket und seine Abhängigkeiten.

1. Wähle **Aufnahme starten**. Nach 9,5 Sekunden endet der simulierte Transfer.
2. Prüfe die Signale und wähle **Episode speichern**.
3. Ziehe in **Episoden** am Zeitregler. Vergleiche Kamerabilder, Gelenke und Greifer.
4. Unter **Abdeckung** siehst du, welche Varianten fehlen. Eine wiederholte Wiedergabe liefert keine unabhängige zweite Demonstration.

Oben links kannst du deinen Projektnamen und dein Logo setzen. Die Daten der Demo liegen standardmäßig im eigenen Benutzerverzeichnis unter `.birch/simulation`. Beende den Dienst im Terminal mit Strg+C. Der Sitzungslink ist privat.

### Ein vollständiger Lernversuch

Unter macOS oder Linux in einem frischen Arbeitsordner ausführen. Die Simulation läuft lokal auf der CPU.

```sh
git clone --branch v1.2.0 --depth 1 https://github.com/Exokern/birch.git
cd birch
uv venv --python 3.13 .venv
. .venv/bin/activate
uv pip install ".[simulation,kinematics]"
birch practice ../versuch --lang de
birch practice ../versuch --verify
```

Öffne `../versuch/REPORT.md`. Zwei von 20 Versuchen erreichten die Zielpose, obwohl das Werkstück falsch abgelegt wurde. Nur die 18 bestätigten Demonstrationen flossen ins Training ein. Bei acht neuen Startlagen waren die geometrische Lösung und die gelernte Bewegung gleich erfolgreich. Deshalb empfiehlt BIRCH in diesem Fall die vorhandene Lösung.

Die Gegenprobe verändert die angenommene Lage des Werkstücks.

```sh
birch practice ../versuch --stress
python evaluations/placement_recovery.py ../versuch
```

Bei einem Fehler von 6 mm in Y blieben in dieser Simulation beide Verfahren erfolglos. Nach einer Korrektur anhand separater Referenzpunkte gelangen jeweils wieder acht von acht Ablagen. Die Referenzpunkte sind künstlich und rauschfrei. Die Messung gilt für diese simulierte Zelle und sagt nichts über eine echte Kamera. [Versuch und Daten](learning.md)

### Ein eigenes Projekt fortsetzen

> BIRCH, lege für diese Anlage eine private Projektakte an. Halte die nachgewiesene Konfiguration, Versionen, Tests und offenen Fragen fest. Prüfe beim nächsten Aufruf zuerst, was sich geändert hat.

Gib dem Agenten bei späteren Aufrufen Zugriff auf denselben Projektordner. Die Akte bleibt auf deinem Rechner. Prüfe vor der Freigabe, welche Inhalte dein KI-Dienst überträgt. Persönliche Daten, Zugangsdaten und vertrauliche Aufnahmen gehören in keine öffentliche Fehlermeldung.

[Projektakte](../skills/birch-robotics-engineer/references/evidence.md) · [Technische Prüfungen](engineering.md) · [Datenaufnahme und ROS 2](recording.md) · [Training](learning.md)

[Mitmachen](../CONTRIBUTING.md) · [Apache-2.0](../LICENSE) · [Hinweise](../NOTICE) · Auch von EXOKERN: [ROS 2 Robot Drivers](https://github.com/Exokern/awesome-ros2-robot-drivers), [Robot Skill Spec](https://github.com/Exokern/robot-skill-spec)
