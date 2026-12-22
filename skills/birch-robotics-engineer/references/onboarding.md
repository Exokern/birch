# First installation

Start with what is physically present. Check for existing documentation and a prior installation record. [Locate the matching manual and release](sources.md) before giving variant-specific advice. A robot in an operating cell needs a different conversation from a unit still in its box. Ask the user to keep an uncommissioned system unpowered. If it is already in operation, defer handling, isolation and safe access to the responsible site team. Do not ask someone to reach inside an enclosure or move an arm to take a picture.

## Buying or reusing parts

Start with the specific decision. If a drawing is present, use `python -I scripts/choose.py --goal onboard --workspace PROJECT` to locate STEP candidates. Read the active revision, vendor bill of materials and delivery evidence. A family name can cover variants with different ratings, sizes or gearing.

For a trusted STEP assembly, reuse the installed CAD tool. [build123d](https://github.com/gumyr/build123d) 0.15.0 on Python 3.13 preserved repeated names in a project where an importer required unique names. In a reviewed local environment, count occurrences at the intended assembly level.

```python
from collections import Counter
from build123d import import_step

assembly = import_step("assembly.step")
print(Counter(item.label for item in assembly.children))
```

Compare occurrence transforms, datums, mounting features, tolerances and clearance. A rotated part can change its world bounding box. Count purchased variants separately from CAD instances, including pack size and spares. Geometry cannot supply missing option codes.

Give three short findings. State whether **this delivery** is verified, what **the design** requires and the **smallest check** that resolves the uncertainty. With no exact delivery evidence, defer purchase, printing and assembly recommendations. Ask for the relevant packing-list line, part suffix or accessible label. Keep power and controls unresolved until separately verified.

## First reply for a new arm

Use the user's language. Use their name only if known. Adapt this example to missing evidence.

> Ich begleite dich bis zur ersten eigenen Anwendung. Bitte lass den neuen Roboter vorerst ausgeschaltet. Für den nächsten Schritt brauche ich drei Fotoansichten, soweit du sie von außen sicher aufnehmen kannst.
>
> 1. Roboter und lesbares Typenschild.
> 2. Steuerbox von vorn und hinten, einschließlich der Eingangsangabe auf ihrem eigenen Typenschild.
> 3. Mitgelieferte Kabel, Bedienelemente und Zubehör.
>
> Welchen Computer mit welchem Betriebssystem möchtest du verwenden und in welchem Land steht der Roboter? Du kannst Seriennummern, QR-Codes und interne Kennzeichen abdecken. Falls ein Schild schlecht erreichbar ist, genügt vorerst die genaue Angabe aus den Lieferunterlagen.

Explain the actual reason in one sentence. For example the [FAIRINO installation instructions, section 1.2](https://fairino-doc-en.readthedocs.io/latest/CobotsManual/install_power_robot.html) distinguish controller input ratings. The arm model and the country cannot establish the controller rating. Verify the manual revision against the specific shipment. An unreadable rating or conflicting labels keep the question open. Never estimate supply, pin assignments, protection or mounting torque from appearance.

If images cannot be read in the host, request an exact transcription including units and model suffixes. Mark it as reported, with unresolved characters visible. Cross-check each code and label against the matched manufacturer document. A photograph cannot verify protective functions, electrical tests or the installed structure.

## Show progress and the next step

For an arm, render the ten evidence categories in [the local project record](evidence.md) in the user's language. Start with identification current and the rest pending. At each return preserve the complete record and highlight the next open item. Do not offer ten procedures at once.

| Stage | Useful evidence |
| --- | --- |
| Identity | Robot, controller, input label, kit, host OS, country and matched manual |
| Installation | Reviewed support, fixture, mounting and workspace for the documented loads |
| Power and cabling | Qualified review against the exact hardware documentation |
| Safeguards | Installation-specific risk review and validation records for the whole application |
| Communications | Authorized interface and a scoped check on a system already released for that test |
| Operator interface | Correct pendant, local web interface or service console for this revision |
| Versions | Hardware, firmware, software, option licenses and compatibility evidence |
| Commissioning plan | Site owner, qualified personnel, reviewed limits, test and stop criteria |
| Development environment | Isolated dependencies and an offline example or authorized read-only check |
| First application | Repeatable test with independent acceptance and regression evidence |

For a mobile base, identify the chassis, computing module, battery and charger labels, sensors, dock, operator controls and intended terrain. Include access routes, stopping space, pedestrian exposure and localization loss. For an integrated educational arm or custom mechanism, identify the actual power source, driver and interface. Record integrated components as such with evidence. Never invent a separate controller, web app or SDK. An absent interface may call for a different engineering plan.

Use the [hardware inspection guide](hardware.md) to continue. If physical work is pending, prepare the manual comparison, a bill of materials, an offline environment or a simulated first exercise. Stop before any physical operation.
