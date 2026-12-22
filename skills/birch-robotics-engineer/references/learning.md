# Dataset inspection and curation

Begin with [the clock checklist](timing.md). First search the original sensor timestamps, recording configuration, clock logs, command issue times and independent timing observations. Ask the data owner for the missing evidence when it changes the decision. A training run on an existing dataset may be useful as an offline experiment with timing still open. Report that limitation before the run and preserve it on handoff.

Trace each episode to its original session before splitting. An action column or a default `train` label can come from a policy under test. Keep those rollouts separate. If a project deliberately reuses them for learning, record their new role and reserve fresh independent trials. Preserve raw measurements independently of model formats and capability manifests. Take a small sample across sessions, devices, failures and time ranges. Do not load pickle files, repository scripts or unreviewed checkpoints to inspect an unfamiliar dataset.

For files in a synced folder, verify local availability, size and any published checksums before reading the dataset. A file listing can include cloud placeholders. If a shard is incomplete, identify it and verify a stable local copy before retrying. Preserve the original. Never silently drop the affected episodes or send private recordings to a service.

## Trace a single episode

Record names, shapes, units, frame definitions, clocks, action origin and order, calibration and gripper convention. Inspect one aligned visual event near the beginning, middle and end. Distinguish commands from observed positions, execution from intervention and completion from a user's save decision. Check frame loss, repeated frames, clock resets, skew, sampling gaps and saturation. Within each episode, future observations must never enter prediction inputs. Reconstruct target actions only from a documented method and validate them independently.

Use the recorder's **Episodes** view or an existing visualizer. Review frames and joint changes at the same time. For LeRobot, verify the installed version and use its [dataset tools](https://huggingface.co/docs/lerobot/using_dataset_tools) or local viewer. A rendered graph can hide duplicated originals or corrupted metadata. Check the underlying rows.

## Review the collection

- Run `birch audit PROJECT` if the local recorder was used. It checks decision records, files, technical context, signal quality, repeated sources, shifted copies, coverage tags, channel travel, velocity and acceleration. A sign reversal may be a correction or noise. Inspect the footage before deciding. Angular wrapping, differentiation noise and unit changes affect these measures.
- Keep failed, discarded, unknown and interrupted takes available for diagnosis. Separate positive supervision from negative demonstrations. A saved episode with good signal quality still needs an independent success label when the task requires one.
- Compare initial positions, orientations, part types, tools, lighting, backgrounds, operators and disturbances with deployment conditions. Examine combinations as well as marginals. Give a concrete next acquisition recommendation supported by counts, for instance a missing rear-left start with an angled part. Avoid extrapolating from unlabelled examples.
- Split by original demonstration, then by higher-level unit such as user, object, shift, installation or day when required. Put resampled views and augmentations of each take in the same group. Near-duplicates need additional review. Freeze the split before choosing a model. Fit normalization only on training examples.
- For LeRobot v3, reconcile each episode's declared chunk, file, first and exclusive last global index, frame sequence and per-episode timestamps. Preserve conflicts for review. Raw concatenation can duplicate examples even when total counts appear plausible.

## Reconcile LeRobot reports

With [rdq 0.3.5](https://pypi.org/project/rdq/0.3.5/) and [LeRobot Doctor 0.2.0](https://pypi.org/project/lerobot-doctor/0.2.0/) in an approved environment, use one immutable local copy. Set `DATA` to its absolute directory and `OUT` to a new private folder outside it. Keep both reports local. They contain paths.

```sh
rdq check "$DATA" --json "$OUT/rdq.json"
lerobot-doctor check "$DATA" --checks metadata,temporal,actions,consistency --json > "$OUT/doctor.json"
python -I scripts/engineer.py dataset-reports "$OUT/rdq.json" "$OUT/doctor.json"
```

Run these individually. A failing review can still write a report. Inspect `status`, `worst_finding`, `gaps` and the indexed source checks together. Matching paths do not establish identical bytes. Reconcile declared and physical frame counts before splitting. Verify clocks, media and action units separately. The [tested development revision](https://github.com/jashshah999/lerobot-doctor/tree/38681941b6866c6d97d49502ab991c21dfbb9d9b) can return PASS when it skips kinematics. Its action check cannot establish actual joint motion.

Keep flagged intervals for review. An idle interval can be a required hold. Derive filter thresholds on training episodes only. Compare against unfiltered training and a last-command baseline on one frozen holdout.

## Example of a failed independence assumption

The public [YAM joint data](https://huggingface.co/datasets/Dimios45/yam-pick-duster-200) and [end-effector view](https://huggingface.co/datasets/Dimios45/yam-pick-duster-200-ee) describe the same 200 demonstrations. The release audit checks paired timing and gripper sequences against a shifted and inverted pairing. The nominal rates differ. Verify whether zero means open or closed before interpreting the values. The [audited revisions and reproduction steps](https://github.com/Exokern/birch/blob/v1.10.0/docs/validation.md) have a shard conflict and a count discrepancy, so keep the raw sources separate. A format change cannot create an independent test.

## Export

Choose `purpose: evaluation` in the signal profile to reserve a collection before training. The recorder excludes these takes from training export. The numerical audit of companion exports checks the lead from the latest observation stamp to the next command. A missing `min_next_action_lead_ms` means no lead has been established. A positive value leaves inference latency and clock calibration to be measured.

Use `birch export PROJECT NEW_DATASET` with the learning extra. Set `--fps` only after checking the intended rate. It cannot exceed the slowest required stream. No silent interpolation or reuse of an input sample is allowed. Compare the stored source stamps in `meta/alignment.jsonl` with the forecast horizon and verify causality for the chosen training task. Review derived labels before explicitly allowing them. Use `birch dataset NEW_DATASET` to recheck the numerical projection. Reopen a sample with LeRobot and inspect image content and action units. Then use [policy selection](policies.md).

## Materialize the training split

Start with `birch dataset DATASET`. If `training_exclusion` appears, identify the training collection separately. BIRCH checks declared splits, earlier BIRCH holdout folders and the [LeRobot evaluation layout](evaluation.md#replay-a-lerobot-evaluation). A detached copy can lose those clues. Verify source records even when no warning appears.

For compatible local LeRobot v3 data run `birch split-lerobot DATASET NEW_DIRECTORY --holdout N` with the learning extra. Supply verified source IDs with `--groups FILE` when recorder provenance is unavailable. This wrapper uses LeRobot dataset tools and checks the state and action rows and vector statistics per partition. Keep the original timing evidence with the partition manifest. Review task labels, group independence, videos and units separately. Give the trainer access to the train partition only. See the [native ACT example](https://github.com/Exokern/birch/blob/v1.10.0/docs/edge.md).
