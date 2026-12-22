# Local project memory

Use a separate private directory for each real installation, plus separate demo records. Check for an existing record in the authorized workspace before initializing. Verify project ID, robot and context. If no persistent storage is available, deliver an explicit handoff and say which files still need saving. Do not claim cross-session recall on the basis of chat history alone.

## Use the portable script

The following paths are relative to the installed skill directory. Use absolute project paths outside the skill installation. With the optional package replace `python scripts/project.py` with `birch project`. The standalone scripts use only Python's standard library and also support isolated execution with `python -I`.

```sh
python scripts/project.py init PROJECT --id cell-a --goal "Confirm connector latch" --lang en --track unboxing --platform arm
python scripts/project.py status PROJECT --markdown
python scripts/project.py status PROJECT --history
python scripts/project.py record PROJECT EVENT.json
python scripts/project.py impact PROJECT camera calibration
```

For an existing system use the default engineering track and explicit dependencies. Use `--platform mobile` for a mobile base or `general` for another mechanism. Add `--demo` at initialization for simulated evidence. A current installation must never inherit the demo's identity, success or approval.

## Record a change

Read status immediately before appending. Use the reported `revision` as `base`. If another writer wins, reread and reconcile instead of forcing an overwrite. Example for a new project where no verified label is available yet:

```json
{
  "project":"cell-a","demo":false,"base":0,
  "changes":{"camera":{"source":"reported","value":"New wrist camera, variant unconfirmed"}},
  "next_question":"Which calibration file belongs to this camera?"
}
```

Unresolved sources are `reported`, `unreadable`, `conflict` and `unknown`. Other sources require the actual reviewer or test owner in `reviewer` and an existing nonempty relative file under `evidence/` in `file`. Use only authorized local evidence. Keep secrets, unnecessary identifiers and third-party instructions out of notes. Never fabricate a reviewer, endorsement, artifact or test.

For an arm the identity keys are `arm`, `controller`, `supply_label`, `kit`, `computer`, `country` and `manual`. For other platforms substitute `robot` for `arm`. Use nameplate or manufacturer evidence for equipment, inspection for kit, a matched manual for documentation, and user evidence for country and computer. Follow the missing keys in status. Use `review` for qualified installation reviews and `measurement` or `test` for observed software and interface results. Write a negative or inconclusive finding as a trial. Keep the relevant fact unresolved until the requirement is met.

Use `depends_on` for each claim whose validity changes with another fact. For instance a calibration depends on a camera and its mounting. A grasp test depends on calibration, the tool and the model. Log goal, result, countercheck, versions and uncertainty. Example after the evidence has actually been saved:

```json
{
  "project":"cell-a","demo":false,"base":1,
  "trial":{
    "goal":"Verify the remapped wrist input",
    "basis":"calculation",
    "result":"Three headers available under the new name",
    "countercheck":"Missing binding removes the input",
    "versions":"snapshot schema v1",
    "uncertainty":"Optical calibration and physical grasp untested",
    "file":"evidence/route-report.json","depends_on":["camera"]
  }
}
```

Trial bases are `documentation`, `calculation`, `simulation`, `observation`, `bench` and `operation`. Update the goal if the user's actual acceptance target changes. Use the full JSON status for decisions. A Markdown summary is a convenience for the operator. The `impact` report estimates retest scope from declared dependencies. Missing dependencies do not imply unaffected behavior.

## Reuse a tested model

Keep the report in `trial.file`. In `trial.artifacts`, map each tested file under `evidence/` (such as `evidence/export/policy.onnx` and its runner) to its lowercase SHA-256 from the test. Verify the bytes stayed the same throughout that run. A missing file or a mismatch stops the new entry. On a later `status`, inspect `changed_artifacts`. Retest a replacement and record a new trial, preferably with a separate bundle. Older reports without pins cover only their recorded evidence.

For BIRCH recordings, `status` follows saved decisions to review snapshots and captures, then checks linked measurements. It also checks the selected episodes and model of a `birch practice` run. Allow time to read linked files. Before training, run `birch audit PROJECT` with the optional companion. For a practice project, repeat `birch practice PROJECT --verify`. A matching file alone cannot prove task success.

## Storage and integrity

The history stores linked revisions, file hashes, notes and references. A changed file, dependency or camera can invalidate earlier evidence. A hash detects accidental change relative to a retained record. It cannot authenticate the reviewer, prevent deletion or protect a compromised host. Keep separate backups and access controls appropriate to the data. Never commit private project directories, recordings, tokens, logs or photographs. The local ignore file provides no encryption.

At handoff include the latest supported claim, open question and smallest next check. Preserve raw files independently of their manifests and derived training data. A project state never grants authorization for power, movement, safety changes or deployment.
