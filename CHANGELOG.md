# Changelog

## 1.10.0

- [Check robot motion in a shared MuJoCo scene](skills/birch-robotics-engineer/references/evaluation.md#check-modeled-joint-positions). BIRCH now reports the limits for each kinematic tree alongside the whole scene. For episodes that end on an event, compare the observations with the simulator's actual step count. A missing final observation keeps the trace incomplete.

## 1.9.1

- Keep [LeRobot evaluation recordings and held-out data](docs/validation.md#keeping-evaluations-out-of-training) out of training suggestions, local fits and new splits. Preserve the holdout label when a new partition leaves its original directory. Inspection and replay remain available.

## 1.9.0

- Replay [native LeRobot PushT evaluations](docs/validation.md#native-lerobot-recordings) with `birch verify-pusht --lerobot EVAL_DIR`. Compare existing policies on matching starts without loading a model. Report geometric coverage, reward, episode boundaries and targets outside the action space separately.
- [Rebuild the Fetch project on CPU](examples/fetch/README.md) from demonstration collection to a standalone model. Recheck the exported files in simulation and run inference without the training environment.
- Stop the release packager before it writes a ZIP when the Claude plugin version differs from the project version.

## 1.8.0

- Check [sampled MuJoCo joint positions](skills/birch-robotics-engineer/references/evaluation.md#check-modeled-joint-positions) between policy observations. The included simulator now reports missing joint ranges separately from task success.
- Compare [rdq and LeRobot Doctor reports](skills/birch-robotics-engineer/references/learning.md#reconcile-lerobot-reports) locally with `birch check dataset-reports`. Inspect skipped checks and frame conflicts before filtering. [Removing flagged SO-101 episodes did not help](docs/validation.md#should-we-drop-demonstrations-with-idle-intervals).
- Test the [install guide](docs/install.md) against the package version, including fixed commands and ZIP filenames. Keep the Claude plugin version in sync.

## 1.7.0

- [Check a VQ-BeT export on another CPU](docs/edge.md#check-another-cpu) without installing LeRobot there. Set limits per action axis at export time. Private frames and targets are retained separately only with `--save-replay`.
- Keep the original bundle intact. Create the target bundle only if the trusted model, runner, recordings and predictions pass the check. A failed numerical check identifies the first episode, frame and action axis outside the limit.
- Preserve PushT trial results on a trajectory mismatch. Report changes in task outcome separately. See the [Mac and Linux measurements](docs/validation.md#transferring-a-policy-between-macos-and-linux).

## 1.6.0

- Export a single-camera LeRobot VQ-BeT checkpoint for [offline CPU replay](docs/edge.md#single-camera-vq-bet) using NumPy and PyTorch. Verify the complete recording in a separate interpreter before handing over the package.
- Reproduce the [PushT transfer](docs/validation.md#replaying-a-sampled-policy) on 36 reserved starts. Both policies reached the target 18 times and matched on all 8,357 steps. The report includes rejected conversions and a stationary control.

## 1.5.0

- Reopen a recording project with `birch project status PROJECT` or the portable skill. Trace changed recordings, reviews, decisions, measurements and the practice model to affected results. See the [replay checks](docs/validation.md#reopening-a-recorded-project).
- Keep lost decisions visible and excluded. Preserve episode numbers after a folder disappears. Reject incomplete review snapshots before training.
- Link a [trial to its tested files](skills/birch-robotics-engineer/references/evidence.md#reuse-a-tested-model) so a different export or runner calls for a fresh check.

## 1.4.0

- Compare a shorter ACT execution interval against the original checkpoint and a stationary control on the same PushT starts. Use `birch compare-pusht --act-execute N` for evaluation and `birch verify-pusht` to check the recorded actions.
- Publish [development and reserved results](docs/validation.md#how-often-should-act-use-a-new-observation), including settings that did not help. The pinned weights and training procedure are unchanged.

## 1.3.0

- Look up local manual passages and public SDK versions. Check document identity and distinguish an ambiguous or incomplete search from a usable lead. See [reference checks and limits](docs/validation.md#versioned-reference-checks).
- During onboarding and diagnosis, count candidate PDFs without automatically opening them. Find the pinned Hugging Face Papers skill for separate review. See the [source guide](skills/birch-robotics-engineer/references/sources.md).

## 1.2.1

- Keep guided recording setup usable when a camera mount has no local camera definition. Show recorded and policy view names separately. Inspect action declarations and ONNX file names without loading weights or assuming the active configuration.
- Check a full recording with `export-onnx --verify-all` and retain the tested runtime optimization. Expose the first mismatching frame and accept `rgb=` for single-view calls. See [CPU replay](docs/edge.md#check-the-application-in-a-second-interpreter).
- Install all four skills via the Claude Code plugin. Check that plugin and companion versions match. The [install guide](docs/install.md) contains the host commands.
- Publish the [simulated Fetch results](docs/validation.md#fetch-demonstration-and-reset-sensitivity), one [Claude Code session](docs/validation.md#claude-code-session) and both series of [RLE-Bench measurements](docs/validation.md#independent-task-verifiers-in-docker), including the lower scores.

## 1.2.0

- Install `birch-robotics-engineer` in an existing project or open the new project ZIP in Codex or Claude Code. Keep using `birch` for the optional command-line companion.
- Inspect local files without starting the project, resume recorded work and test selected integrations in isolated environments. Separate hardware documentation, observed signals and unknowns.
- Evaluate the success criterion from a Robot Skill Spec 0.3 manifest. Keep unknown evidence and conflicting observations visible.
- Convert supported LeRobot ACT models into a standalone `predict(state, images)` application. Check it against the native policy in a separate interpreter, including invalid inputs and a repeat call. Require an additional Core ML CPU check when requested. Keep private replay frames out of the delivery.
- Read selected episodes from partial local recordings. Use CPU builds of PyTorch for locked Linux training and replay. See [the measured results and limitations](docs/validation.md#assistant-behavior).

## 1.1.1

- Fix `birch skills stage` for the four bundled skills. GitHub CLI can label releases with the full `refs/tags/` prefix. Reject a different revision, branch or duplicate source field. External skills still require the exact commit.
- Stop on a short read or a file change during hashing. For unreadable LeRobot Parquet data, identify the affected shard and ask for a verified local copy.

## 1.1.0

- Choose simulation, learning and compute independently, inspect existing projects and keep preferences scoped to one project. Try `birch setup --guided` or work directly in chat. Test MuJoCo or Newton against an analytic free-fall reference.
- Look up engineering skills and specific robot tasks separately. Inspect pinned GitHub sources in a private review directory before installation. See the [task store](store/).
- Resolve a chat or dictated request against an observed scene. Try a simulated pick with an open-jaw countercheck. Check selected cloud clients and a bounded cost estimate without submitting jobs.
- Install [Robot Check](skills/robot-check), [Robot Task Verification](skills/robot-task-verification) and [Robot Policy Deployment](skills/robot-policy-deployment) independently or run them through the companion. Use strict exit codes when a failed check must stop an experiment.
- Split LeRobot datasets by original recording, work with standard local ACT checkpoints and compare native inference with a fixed-shape ONNX export. The [reference experiment](docs/edge.md) includes an independent closed-loop check.
- Strip exporter stack traces carrying local paths and keep interrupted camera renders out of final MCAP files. Document [supplier decisions](docs/decisions.md), unresolved access and [observed failures](docs/validation.md).

## 1.0.1

- Separate the timing evidence for a new series from a past pilot. An unmeasured sample skew now appears as unknown. Measured zero stays zero.
- Check whether evidence expires or projected drift exceeds tolerance even with continuous recording. The planner checks the requested series and the live recorder checks the minimum take before starting.
- Stop the local recorder with Ctrl+C without a traceback. An interrupted recording reopens for review and stays outside training.

## 1.0.0

First public release of BIRCH, AI Robotics Engineer.

- Portable Agent Skill with one entry point, 17 focused guides and two standalone Python scripts.
- Local project history, change impact, vendor comparison and offline checks for camera routes, mirrored parts, mobile localization and grouped data splits.
- Optional German and English recorder with project identity, MCAP, ROS 2 and JSON Lines inputs, signal and timing checks, diagnostic-only pilots and independent outcome records.
- Static reach and landmark checks, MuJoCo transfer training, saved-weight replay and a controlled position-error experiment.
- LeRobot export, grouped datasets, offline ridge and ACT training, checkpoint recovery and matched PushT simulation.

[Evidence and limitations](docs/validation.md) include cases that failed. No physical equipment was qualified. Use the locked simulation installation to avoid duplicate native libraries in the optional PushT stack.
