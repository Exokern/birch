---
name: robot-task-verification
description: Test a robot task against independent outcome observations, including false success reports, missing or stale evidence, shared signal sources and disagreements. Use for manipulation, mobile robots and other systems where reaching a commanded endpoint may still leave the task incomplete.
license: Apache-2.0
---

# Robot Task Verification

Work in the user's language. Define success as a measurable outcome for the user. Identify a plausible false success before inspecting scores. Work with local records only. Never operate a robot, energize a device or alter a protection.

## Design the test

1. Select a task-specific witness. A part must remain in its target after release. A mobile platform must actually receive charge after docking. Record what marks time zero. Use a task-relevant simulator scorer or an existing validated measurement when it suffices.
2. Translate the agreed criterion into a [measurement plan](assets/dock.json) before viewing holdout results. All rules must pass. Select independent channels, units, operation (`ge`, `gt`, `le`, `lt`, `eq`), threshold, inclusive start and end in integer milliseconds and a maximum sampling gap. Use one rule per signal. Equality fits binary labels. Define tolerances for continuous values. The example thresholds are synthetic.
3. Trace sources back to raw channels. In `lineage`, map each derived channel to its direct parent names. Unlisted names are declared raw inputs. Verify this declaration. A second topic computed from a completion flag cannot confirm the outcome. A shared origin among witnesses of a rule disqualifies corroboration.
4. Map the observations to [trial records](assets/dock-trials.json) with unique IDs. Record `reported` as true, false or null. Check the time mapping independently. Set `aligned` false when uncertain. A row names source, signal, unit, value, signed time offset and whether independence was checked. Leave missing readings missing. Use the separate basis values `fixture`, `simulation`, `bench` or `operation`.

## Score and challenge

From this skill directory use Python 3.11+ or replace `python -I scripts/verify_task.py` with `birch verify-task` in a companion environment.

```sh
python -I scripts/verify_task.py assets/dock.json assets/dock-trials.json
python -I scripts/verify_task.py assets/place.json assets/place-trials.json
```

Both synthetic fixtures produce two passes, one measured failure, two unknowns and one conflict. The second trial exposes a false success. The sixth exposes a false negative. Verify the exact boundary samples and all samples between them, including every requested witness. Incomplete coverage, disputed independence and unclear clocks keep acceptance open. Disagreement on the criterion at an aligned instant gets a separate conflict. Do not fill missing readings with interpolated success.

Keep the original measurements, plan, event definition, source graph, version, result and file digests together. Return the failed times and the smallest follow-up observation that would settle each open case. Report the denominator including unresolved trials. A software verdict depends on the supplied measurements and cannot attest to sensor integrity, motion safety or physical process capability.

Use `--strict` when every supplied trial must pass without a conflicting application report. It exits 3 for any failure, unknown result, conflict or false negative. The mixed examples above should fail that check. The default exit code reports whether the calculation ran.
