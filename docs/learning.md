# From a demonstration to an evaluated model

Choose an acceptance test and the strongest existing procedure first. Keep independent starting conditions for evaluation. A model that predicts the next command well can still fail every attempt. The examples run locally and provide no way to control a physical robot.

## First exercise with no hardware

From a [source checkout](install.md#source-checkout), activate the environment and install the simulation extra. Choose a new output directory.

```sh
uv pip install --python .venv ".[simulation]"
birch practice ../transfer
birch practice ../transfer --verify
birch audit ../transfer
```

Read `../transfer/REPORT.md`. MuJoCo simulates contacts, gravity and a free part. For a successful transfer, the part must be at rest on the fixture for at least 0.5 seconds after release and within 4 mm and 4° of its target. Two of 20 attempts reach the endpoint while failing this test. The retained 18 demonstrations supply the fit. Eight new starts test all three procedures.

| Method | Successful transfers | What this shows |
| --- | ---: | --- |
| Nearest replay | 2/8 | A similar starting point may require a different path |
| Fitted trajectory | 8/8 | The fitted trajectory generalizes to these eight poses |
| Geometric procedure | 8/8 | The existing procedure also meets this test |

Keep the geometric procedure for this case. The fit uses known starting poses. Image-based perception, physical contact parameters and the installation are open questions. [Run](evidence/practice.json) · [Reloaded weights](evidence/reload.json)

## Make the same task fail

```sh
birch practice ../transfer --stress
birch practice ../transfer --render ../miss.mcap --trial 1 --method regression --offset-mm 0 6
birch inspect ../miss.mcap
birch replay ../transfer ../miss.mcap
```

After closing the replay server with Ctrl+C, install the kinematics dependencies to reproduce the correction.

```sh
uv pip install --python .venv ".[kinematics]"
birch landmarks examples/camera/landmarks.json
python evaluations/placement_recovery.py ../transfer
```

The [216 trials](evidence/offsets.json) change only what the procedures **believe** about the initial position. Both the fitted and geometric versions retain 8/8 at ±6 mm along X but fall to 0/8 at ±6 mm along Y. The arm endpoint can still look correct. The [recovery experiment](evidence/recovery.json) uses separate static reference points to correct the +6 mm Y error. Both methods recover 8/8 with the same weights and object positions. Timing remains a separate question. This sensitivity applies to the simulated scene.

## Build a dataset from your own project

Use the [recording guide](recording.md) first. Start with originals on local storage. Keep training and final tests separate. In an isolated Python 3.13 environment install `".[learning]"` using uv. LeRobot 0.7.1 requires Python 3.12 or later.

```sh
birch audit PROJECT
birch export PROJECT NEW_DATASET
birch dataset NEW_DATASET --images
birch train NEW_DATASET NEW_BASELINE --seed 42
birch evaluate NEW_DATASET NEW_BASELINE
```

- Inspect exclusions and coverage before exporting. Supply `--profile PROFILE` to select one signal contract. A repeated source, changed evidence, diagnostic pilot, failed take or unsupported success claim needs review. Preserve failed attempts as diagnostic material.
- Keep original MCAP files. Export uses one grid, requires unique samples within tolerance and preserves source identity. Check `min_next_action_lead_ms` where available. For an observation at tick `i` the forecast target starts at `i+1`. The actual label must follow the observation. At 10 Hz this nominal horizon is 100 ms. Include timing uncertainty, sensing delay and the model's inference budget.
- A trajectory from hand guidance may lack command labels. An approved project-specific derivation needs a defined frame, delay, controller semantics and a countercheck. Record `action_kind` as `derived` with its `derivation`. Only after review use `--allow-derived` on audit and export. Never relabel measured state as issued commands.
- Review tag combinations, actual starting poses, corrections, velocity extremes and failure modes. Differentiated signals amplify noise. Before requesting more examples, identify an underrepresented condition such as a rotated connector at the back left. Check the new condition against a held-out set.
- Keep original demonstrations together across transformations, views and formats. For other datasets add `--groups GROUPS.json` and, for multiple views, `--view NAME`. With only episode IDs, independence by operator, session or scene remains unproven. Inspect the recorded split and remove leakage before drawing conclusions.

### An optional visual experiment

```sh
birch train-act NEW_DATASET NEW_VISUAL --steps 100 --seconds 180 --checkpoint-every 50
birch evaluate-act NEW_DATASET NEW_VISUAL
```

This CPU experiment uses a small LeRobot ACT policy, state, RGB and future action chunks. Inspect the actual checkpoint and `run.json`. The time limit covers optimization checks between steps. Input decoding, saving, final scoring and an in-progress update can add time. [Resume instructions](../skills/birch-robotics-engineer/references/training.md) and [evaluation guide](../skills/birch-robotics-engineer/references/evaluation.md). Keep private data local and define the cost, stop conditions, storage and retrieval plan before any remote work.

## Reproduce the public data experiments

Review [the pinned sources and terms](../evaluations/samples.json) first. The first command previews sources and sizes without downloading. Only use `--fetch` for permitted downloads. Change output paths for new experiments. The optional SO-101 video set alone is approximately 1.79 GB.

```sh
python evaluations/fetch_samples.py yam pusht so101 so101-video
python evaluations/fetch_samples.py yam pusht so101 --fetch ../samples
python evaluations/fetch_samples.py yam pusht so101 --verify ../samples
python evaluations/yam_audit.py ../samples
birch check split examples/learning/groups.json
```

Keep the samples locally readable throughout an experiment. On a synced volume, a file can still show its expected size after its contents have been offloaded. If a read is short or a Parquet shard cannot open, preserve the original and check sizes and digests against the source. For these public fixtures, use a new local directory and rerun `--verify` before retrying the experiment.

The [YAM audit](../examples/learning/audit.json) pairs 200 joint episodes with 200 end-effector representations. It checks 76,307 owner-selected joint rows at 25 Hz and 30,462 pose rows near 10 Hz. Every gripper trace fits its paired view better than a cyclically shifted pairing. Mean absolute errors were 0.0077 paired, 0.1711 shifted and 0.8930 inverted. The two views cannot provide independent train and test sets. Keep 160 original demonstrations for training and 40 for holdout across both views.

**Investigate the files before training.** Episode 168 also appears as 302 extra rows outside its declared owning file. All 302 states and 284 actions differ. The default strict read rejects the conflict. The explicit `--declared-only` experiment below uses the declared owner for this pinned revision and reports the ignored rows. Preserve both versions. This hypothesis does not resolve which data is authoritative. Two source IDs never exceed a half-scale closing command. Inspect the actual motion and feedback before interpreting success.

```sh
birch train ../samples/joint ../yam-run --groups examples/learning/groups.json --view joint --declared-only --seed yam-demo-v1
birch evaluate ../samples/joint ../yam-run
birch train ../samples/trivien ../arm-run --seed 42
birch evaluate ../samples/trivien ../arm-run
birch dataset ../samples/lerobot --images
birch train ../samples/lerobot ../push-run --seed 42
birch evaluate ../samples/lerobot ../push-run
```

For the optional visual checks, run

```sh
python evaluations/fetch_samples.py so101 so101-video --fetch ../video
birch dataset ../video/trivien --images
birch train-act ../video/trivien ../arm-visual --steps 40 --seconds 300 --threads 2 --checkpoint-every 20 --batch-size 4 --eval-count 32
birch evaluate-act ../video/trivien ../arm-visual
birch train-act ../samples/lerobot ../push-visual --steps 200 --seconds 360 --threads 3 --checkpoint-every 100 --eval-count 128 --batch-size 8
birch evaluate-act ../samples/lerobot ../push-visual
```

The decoder checked 84,695 frames per SO-101 camera, two streams, and 25,650 embedded PushT images. Decoded frames and correct presentation times cannot verify the camera and robot clocks used at acquisition. The historical experiments are exploratory. See [the measured errors and limitations](validation.md#offline-learning).

For standard LeRobot checkpoints, see [native training, conversion and independent replay](edge.md). The compact experiment above and the native trainer have separate checkpoint and action conventions.

### Repeat the filtering comparison

With the verified SO-101 sample above and the baseline extra, add `rdq==0.3.5` to an isolated evaluation environment. From the repository root run the [offline comparison](../examples/learning/idle_filter.py).

```sh
python examples/learning/idle_filter.py ../samples/trivien
```

The script checks the pinned input digest, training-only exclusions, unchanged holdout groups, action scales and per-axis errors. It writes only temporary model files. [Compare the results](validation.md#should-we-drop-demonstrations-with-idle-intervals). To assess your own recordings, [run the upstream tools and reconcile their reports](../skills/birch-robotics-engineer/references/learning.md#reconcile-lerobot-reports).

## Collect, teach and test in PushT

Use a **separate** simulation environment from a source checkout. See [environment notes](validation.md#installation-and-environments) before adding these dependencies. Start in a fresh shell with Git and uv. The following commands use the project's lock file and leave the capture environment alone. Use a new `.venv-pusht` directory. A sync can remove unrelated packages from its target.

```sh
UV_PROJECT_ENVIRONMENT=.venv-pusht uv sync --locked --no-editable --python 3.13 --extra learning --extra pusht
. .venv-pusht/bin/activate
birch doctor
```

With approval, `--fetch` obtains the default two models, about 365 MB. Omit it with an existing verified model directory. These examples use Bash or Zsh range expansion.

```sh
birch compare-pusht ../weights ../collection --purpose demonstrations --fetch --seeds {33000..33019} --threads 2
birch curate-pusht ../collection ../teaching --policy vqbet_pusht
birch audit ../teaching
birch export ../teaching ../lessons
birch dataset ../lessons --images
birch train ../lessons ../simple --seed 42
birch evaluate ../lessons ../simple
birch train-act ../lessons ../student --steps 20 --seconds 180 --threads 2 --checkpoint-every 10
birch evaluate-act ../lessons ../student
birch simulate-pusht ../lessons ../student --seeds 71203 71204 71205
```

The curation step verifies stored actions and images by replay. In the recorded run, nine of 20 VQ-BeT demonstrations passed, yielding 1,611 frames at 10 Hz. Eleven failures stayed outside training. Both learned models reloaded and reproduced their offline errors. The new ACT student achieved **0/3** in fresh simulations. This run establishes a working data path and a rejected candidate. Investigate coverage and task-level errors before spending more compute. The [matched comparison of existing policies](validation.md#matched-pusht-comparison) gives a stronger starting point.

[Deployment review](../skills/birch-robotics-engineer/references/deployment.md) · [Home](../README.md)
