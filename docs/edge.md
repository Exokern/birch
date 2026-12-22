# From LeRobot training to an edge computer

Start with the artifact you have. For a Hub URL, [check the repository type and preview the download](../skills/birch-robotics-engineer/references/deployment.md#resolve-a-hub-reference). If you already have a standard ACT checkpoint, skip training. If you have demonstrations, first confirm clock alignment, action meaning and independent success labels. An edge experiment needs an explicit target, runtime, budget and rollback plan. This walkthrough ends at offline replay and a closed-loop **simulation**. No device receives commands.

## Choose a path

| What you have | What to do first |
| --- | --- |
| Hugging Face repository ID | Identify dataset versus model, exact revision, license and files. Use a permitted local copy. A Hub login on one machine tells you nothing about another |
| LeRobot v3 data | Review a pilot, group by original recording and inspect the actual observations, actions and clocks. See [learning](learning.md) |
| Standard LeRobot ACT directory | Inspect processors, normalization, weights and input contract. Use the checkpoint directly with the [native prediction path](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/inference/policy_runner.py) |
| Standard LeRobot VQ-BeT with one RGB camera | [Check full episodes and the sampled action sequence](#single-camera-vq-bet) with PyTorch on CPU |
| Compact BIRCH `train-act` run | Run `birch evaluate-act DATASET RUN` with its original preprocessing and next-step targets. The standard checkpoint adapter below has a different contract |
| Another architecture, GPU or accelerator | Use a reviewed exporter and native runtime for that model and target. Adapt the recorded trace comparison where appropriate |

A reviewed local model is required. Do not execute downloaded model code or open third-party pickle or PT2 files. Use a new, isolated environment. Some model formats can allocate substantial memory even during inspection. Review licenses before downloading or moving weights and data.

## Prepare one environment

From the release checkout, use Python 3.13, [uv](https://docs.astral.sh/uv/) and a POSIX shell. The native training extra adds Accelerate. Keep simulation separate from live data acquisition. See [dependency details](validation.md#installation-and-environments).

```sh
UV_PROJECT_ENVIRONMENT=.venv-act uv sync --locked --no-editable --python 3.13 \
  --extra learning --extra native --extra conversion --extra edge
. .venv-act/bin/activate
birch doctor
```

The lock uses [CPU builds of PyTorch](https://docs.astral.sh/uv/guides/integration/pytorch/) on Linux. If the target needs GPU training, use its approved PyTorch and driver combination in a separate environment. Retest the native model and any export there.

For an existing recording, proceed offline. To generate `../lessons` for the example, add `--extra pusht` to the sync command before running the [PushT simulation and export](learning.md#collect-teach-and-test-in-pusht) with `../weights`. Those commands can download public models. The simulator adds Pymunk, which may need a local build on Linux ARM64. Training and exporting a recorded dataset can skip the simulator.

```sh
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2
birch dataset ../lessons --images
birch split-lerobot ../lessons ../partitions --holdout 2
```

The splitter uses [LeRobot dataset tools](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/datasets/dataset_tools.py) and writes separate `train` and `holdout` directories. With no BIRCH provenance, provide a verified `--groups` file mapping each episode number to its original source ID, for example `{"0":"session-a","1":"session-a","2":"session-b"}`. Select `--view NAME` for a multi-view mapping. Group by the strongest source of dependence, such as session, part or operator. Avoid splitting two representations of one demonstration.

Keep `manifest.json`, both group maps and the original alignment records. BIRCH 1.9.1 also records `holdout` inside the new partition's `meta/info.json`. For older outputs check the outer manifest, since both folders can claim `train`. Give external trainers only the `train` directory. See [the handoff check](validation.md#keeping-evaluations-out-of-training). Verify IDs, frame counts, state and action statistics, units, image coverage, camera mapping and task semantics. The numeric checks cannot certify camera timing or independence. Keep the holdout away from training, normalization and tuning.

## Single-camera VQ-BeT

Use this path if a reviewed LeRobot 0.7.1 policy must run offline without LeRobot. It exports the original PyTorch sampler and normalizers. The resulting CPU application still requires PyTorch and NumPy. If the intended device cannot run those dependencies, leave the transfer open.

The [PushT simulation](learning.md#collect-teach-and-test-in-pusht) produces the local `../weights/vqbet_pusht` checkpoint and `../lessons` recordings used below. Stop after `birch export` in that example. Use its activated simulation environment for the original model. The [example map](../examples/policy/vqbet-pusht.json) declares the recorded camera, state, absolute target positions, units and frame rate. Match `history` to `n_obs_steps` and `steps` to `action_chunk_size`. The tested model uses five observations and five actions. Confirm those values for each model.

From the release checkout, use a fresh local environment. The following commands reproduce the tested macOS arm64 setup. Other targets need compatible CPU builds and a fresh comparison.

```sh
uv venv --python 3.13 ../vq-cpu
CPU=../vq-cpu/bin/python
uv pip install --python "$CPU" --only-binary :all: numpy==2.5.5 torch==2.15.0
birch edge inspect ../weights/vqbet_pusht
birch export-vqbet ../weights/vqbet_pusht examples/policy/vqbet-pusht.json ../vq-out \
  --verify-on ../lessons --runtime-python "$CPU" > ../vq-check.json
```

Expect `exact_replay` and the complete episode and frame counts. The exporter compares raw float32 action bytes in order, starting each episode with its zero-based index as the seed. It checks frame numbers and timestamps on the dataset clock. Actual sensor synchronization needs [a separate check](recording.md#check-the-timestamps). Keep space for decoded RGB frames during verification. Only the model, interface, manifest, verification record and a Git exclusion file remain in the output directory. A mismatch stops publication of that directory.

Keep `../vq-check.json` separately. The [PyTorch loader](https://docs.pytorch.org/docs/main/user_guide/torch_compiler/export/api_reference.html#torch.export.load) can use pickle. Only run the package just produced from trusted local safetensors. A checksum supplied with an unknown package proves no origin. Verify the manifest against the retained digest and the interface against the manifest before importing `deploy.py`. Use the same Torch build, one CPU worker, and `torch.set_num_threads(2)`. Construct `Replay(manifest_sha256)`, call `reset(seed)` for every episode and pass **every** frame to `predict(index, state, images)`, starting at zero. Supply the float32 vector and a dictionary keyed by the recorded RGB view name with an HWC uint8 array. Reset after any failed frame. This interface returns predicted actions only.

### Check another CPU

Run this check before using the bundle in a different environment. Keep your source export. A matching version alone cannot establish numerical agreement [across platforms](https://docs.pytorch.org/docs/2.15/notes/numerical_accuracy.html).

**On the source machine**, decide the error limit for each action axis in its declared unit. The example allows 0.001 world pixels for each of two PushT coordinates. Only use `--save-replay` with permission to retain the original RGB images, states and actions. The default export keeps these private observations out of the model folder.

```sh
birch export-vqbet ../weights/vqbet_pusht examples/policy/vqbet-pusht.json ../source-bundle \
  --verify-on ../lessons --runtime-python "$CPU" \
  --save-replay ../private-replay --max-error 0.001 0.001 > ../source-report.json
```

Source replay still requires an exact match. Keep the report separately. Copy `source-bundle` and `private-replay` only to an approved target. Treat the latter as private recording data. If those data cannot leave the site, use an approved local evaluation there and leave this transfer unverified.

**On the target**, use an independent CPU interpreter with NumPy and PyTorch. This example ran in a local Ubuntu 24.04 ARM64 guest. The checker allows the same PyTorch version or its corresponding `+cpu` package after full replay. It has no option to change the limits.

```sh
uv venv --python 3.13.12 edge-cpu
uv pip install --python edge-cpu/bin/python --only-binary :all: numpy==2.5.5
uv pip install --python edge-cpu/bin/python --only-binary :all: \
  --index https://download.pytorch.org/whl/cpu 'torch==2.15.0+cpu'
```

Use your independently retained source report to set `SCRIPT_SHA` to `target_check.script_sha256` and `CHECK_SHA` to `target_check.sha256`. Verify the script **before** running it. Only use a trusted archive you generated. A digest supplied with an unknown script cannot establish trust.

```sh
printf '%s  private-replay/check.py\n' "$SCRIPT_SHA" | sha256sum -c - &&
  edge-cpu/bin/python -I -B private-replay/check.py source-bundle target-bundle \
    --sha256 "$CHECK_SHA" > target-report.json
```

A pass creates a new `target-bundle` with the same graph and runner. Use `manifest_sha256` from the successful **target report** with `Replay`. The private replay stays separate. A numerical failure returns a nonzero exit code and a report with the first affected episode, frame and axis. It creates no target bundle. Check the environment, input mapping and error units before trying again. Never edit the source manifest to bypass a version mismatch.

[Measurements in both directions](validation.md#transferring-a-policy-between-macos-and-linux) cover one model on ARM64. Repeat the task test below on the target. Replay does not establish safe operation or timing on a robot.

### Reproduce the PushT comparison

[The simulation check](../examples/policy/check_vqbet.py) runs without a controller connection. The second interpreter now needs the simulator too. Run these `uv` commands from the checkout. Its [package exclusions](../pyproject.toml) keep pygame-ce and headless OpenCV as the sole providers of their imports. See the [environment notes](validation.md#installation-and-environments). The default 36 starts reproduce the [published comparison](validation.md#replaying-a-sampled-policy). Use new starts for scoring changes. Add the same `--seeds` to all commands for a different set.

```sh
uv pip install --python "$CPU" gym-pusht==0.1.8 gymnasium==1.4.0 pymunk==6.11.1 \
  shapely==2.2.0 pygame-ce==2.5.8 opencv-python-headless==4.11.0.86
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
CHECK=examples/policy/check_vqbet.py
MANIFEST=$(python -c 'import json; print(json.load(open("../vq-check.json"))["manifest_sha256"])')
python -I "$CHECK" --native ../weights > ../vq-native.json
"$CPU" -I "$CHECK" --bundle ../vq-out --manifest-sha256 "$MANIFEST" \
  --compare ../vq-native.json > ../vq-transfer.json
"$CPU" -I "$CHECK" --hold > ../vq-control.json
```

Compare against a native run on the same platform, with the same ordered seeds. A trajectory mismatch exits with status 1 and preserves the measured rows. Check `comparison.differences` for the affected seeds and fields. `comparison.changed_outcomes` identifies changed task results. Even a matching trajectory needs a separate timing and operating review.

On a minimal Ubuntu ARM64 system, Pymunk 6.11.1 built from source. A missing C compiler stopped setup before any simulation. In the test guest we installed `gcc`, `libc6-dev` and `libffi-dev` before retrying the simulation install. The target-only replay above does not require these tools.

## Train a small local ACT

This is a reproducible pipeline check on simulated data. The example uses four target steps from the current tick and the source image key. No pretrained backbone download, tracking service or Hub push is required. Choose new output names for each run.

```sh
lerobot-train --dataset.repo_id=local/pusht --dataset.root=../partitions/train \
  --dataset.video_backend=pyav --policy.type=act --policy.chunk_size=4 \
  --policy.n_action_steps=4 --policy.n_encoder_layers=1 --policy.n_decoder_layers=1 \
  --policy.n_heads=4 --policy.dim_model=64 --policy.dim_feedforward=128 \
  --policy.use_vae=false --policy.device=cpu --policy.pretrained_backbone_weights=null \
  --policy.push_to_hub=false --trackio.enable=false --save_checkpoint_to_hub=false \
  --seed=42 --steps=1000 --batch_size=4 --num_workers=0 --save_freq=1000 \
  --log_freq=100 --output_dir=../training
MODEL=../training/checkpoints/001000/pretrained_model
MAP=examples/policy/native-pusht.json
DATA=../partitions/holdout
```

Alternatively use the existing public PushT ACT in the [pinned model catalog](../src/exokern_birch/assets/pusht.json) with `MODEL=../weights/act_pusht`, `MAP=examples/policy/pusht.json` and `DATA=../lessons`. It predicts 100 targets and expects a different image key. The training membership of this public checkpoint is unverified. Use different output directories for each experiment.

## Check the application in a second interpreter

For a quick numerical check on the mapped PushT inputs, use the reviewed folders above. Point `--runtime-python` at a trusted Python environment with NumPy and ONNX Runtime, free of LeRobot, PyTorch and the companion. The two tolerances below are absolute errors in world pixels.

```sh
uv venv --python 3.13 ../cpu
uv pip install --python ../cpu --only-binary :all: numpy==2.5.5 onnxruntime==1.32.0
birch export-onnx "$MODEL" "$MAP" ../checked --verify-on "$DATA" \
  --runtime-python ../cpu/bin/python --max-error 0.001 0.001 > ../checked-report.json
```

The default check samples up to 16 frames including the first and last. It compares `deploy.predict(state, images)` with the native predictions, tests rejection of a missing camera and checks a duplicate view for multi-camera models. It repeats the first valid input after the invalid calls. Exact pixel equality can also occur with two dark frames. A rejection flags uncertainty about the images. Determine which physical camera supplied each view separately.

For a full check add `--verify-all` to that command. Check `birch export-onnx --help` on the installed version first. This option and the export setting below require version 1.2.1 or later. `verification.json` reports `coverage` as `sample` or `all`, with the total available and tested frame counts. Full checks replay each selected action horizon in bounded groups. Each group repeats the first input after testing invalid views. The rejection counts sum the checks across all groups. A failing group prevents delivery. For action mismatches, locate the first error by zero-based dataset frame, episode and frame ID, action step and axis. Plan for the time needed to evaluate every observation.

For a numerical discrepancy, verify the mapping and preprocessing first. Try `--optimization disabled` with the same data, tolerances and a new output directory. This changes graph optimization in ONNX Runtime. It leaves conversion, weights and action units unchanged. A verified setting follows the bundle into `deploy.py` and `infer-onnx`. An explicit replay override tests another setting. Compare latency separately. A model can pass numerical replay and still miss its timing or task goal.

The default proof covers ONNX Runtime's CPU provider. For deployment with Core ML on the same Mac, add `--also-verify coreml-cpu` to require a second comparison with that provider on the same inputs. Both providers must pass for the output directory to appear. Check `additional_provider` in `verification.json`. The report records the requested and registered providers. Check the actual target again after changing machine or software.

The delivered folder includes `deploy.py`, `verification.json` and a `requirements.txt` recording the two direct runtime dependencies and tested Python version. Use a platform-specific dependency lock for distribution. Private frame copies are temporary. The report counts calls over one frame interval for observation only. Use the longer comparison below for a predeclared timing budget or a different target computer.

## Record and convert

1. Freeze tolerances before conversion. The [example limits](../examples/policy/limits.json) use 0.001 world pixels per axis, at least 20 observations and no measured calls over 100 ms. These are diagnostic thresholds for one simulation. Select appropriate units, tolerances and deadlines for the actual project.
2. Review the [small model mapping](../examples/policy/native-pusht.json). Verify state order, units, action direction, camera identity, dimensions, time base, processor state and prediction horizon. Do not repurpose pixel coordinates as joint targets.
3. Keep raw frames private. Omit `--save-inputs` for an inspection without retained replay inputs. Use `--start 0 --frames 32` for a window in one episode. The frame index is global. Only the selected episodes need their local data and video files. Keep the original metadata. `--all-episodes` reads the whole recording, up to 10,000 observations. For longer recordings, `--frames-per-episode 2` samples two adjacent observations at the center of every episode. Both modes reset the policy and start a separate delivery check per episode. Each sampled window must fit, with up to 10,000 observations total. Gaps outside the windows remain untested.

```sh
birch edge inspect "$MODEL"
birch infer "$MODEL" "$DATA" "$MAP" ../reference --all-episodes --save-inputs
birch export-onnx "$MODEL" "$MAP" ../export > ../export-report.json
DIGEST=$(python -c 'import json; print(json.load(open("../export-report.json"))["artifact_sha256"])')
```

Inspect the report, model identity, per-episode input checks and bundle. The [PyTorch exporter](https://docs.pytorch.org/docs/stable/onnx_export.html) is used for a restricted ACT path with fixed shapes and reviewed mean/std processors. Preserve the reviewed digest separately. The digest pins the bundle description, model hash, mappings and normalization. Check it independently after any copy. BIRCH removes PyTorch stack traces and graph documentation before hashing the export. Inspect the remaining model, feature names and contract for private details before sharing.

## Call the exported application

For a callable CPU bundle, append `--standalone` to the export command. It copies the same input checks, normalization and output restoration used for replay. Keep the trusted export report separate from the transferred directory. Review the code before first use and check its identity against the report. The function checks the companion scripts, bundle and model on first prediction. Use a read-only copy during inference.

```python
from hashlib import file_digest
import json
from pathlib import Path
import runpy

import numpy as np

entry = Path("../export/deploy.py")
report = json.loads(Path("../export-report.json").read_text())
with entry.open("rb") as source:
    if file_digest(source, "sha256").hexdigest() != report["deploy_sha256"]:
        raise ValueError("unexpected prediction code")
predict = runpy.run_path(str(entry))["predict"]
contract = json.loads((entry.parent / "bundle.json").read_text())["contract"]
with np.load("../reference/inputs/000000.npz", allow_pickle=False) as sample:
    views = {key: sample[key] for key in contract["images"].values()}
    chunk = predict(sample["observation.state"], views)
print(chunk.shape)
```

Pass one state vector in the recorded order and one HWC RGB byte array for a single camera, or the named views above. Since version 1.2.1, single-view exports also accept `predict(state, rgb=frame)` for one camera. Use `images=views` for a dictionary keyed by source. Supply the observation once. Each call returns a fresh chunk of shape `(steps, action_width)` in the declared action units. Python 3.11+, NumPy and CPU ONNX Runtime suffice. Compare against the original on held-out observations and test the actual task separately. The example reads the first saved observation and never sends a command.

Two camera keys with exactly the same pixels leave the view identity uncertain, even if both images are blank. The native and exported runners stop on that observation. Check a frame with a recognisable change in one view, the physical source and the mapping. Different pixels alone do not verify the mapping. Read the ONNX input names from `bundle.json`. The state input in new graphs is `robot_state`.

## Replay on the selected computer

For a first comparison run locally. With permission, transfer the reviewed bundle and private replay inputs to a separate target and use the **original** digest there. The standalone [CPU runner](../skills/robot-policy-deployment/scripts/edge_runtime.py) works with its adjacent `edge.py`, NumPy and [ONNX Runtime](https://onnxruntime.ai/docs/api/python/api_summary.html). Torch is unnecessary on this target. The optional companion offers the equivalent command below.

```sh
birch infer-onnx ../export ../reference/inputs ../candidate --expected "$DIGEST" --threads 2
```

The default uses ONNX Runtime's CPU provider. On a Mac with [the Core ML provider](https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html), compare a second run in a new output folder with `--provider coreml-cpu`. This requests MLProgram on CPU only. Unsupported operators may use ONNX Runtime CPU kernels. Check `setup_ms` separately from prediction latency. The registered provider list alone cannot identify the placement of individual operations. The equivalent application call is `predict(state, views, provider="coreml-cpu")`. Keep an isolated portable CPU comparison.

Return the candidate trace to the authorized comparison machine. Use new paths and keep the approved settings frozen. The snippet adds the expected identity to the preselected limits.

```sh
python - "$DIGEST" <<'PY'
import json
import sys
from pathlib import Path

limits = json.loads(Path("examples/policy/limits.json").read_text())
limits["candidate_sha256"] = sys.argv[1]
with open("../limits.json", "x") as out:
    json.dump(limits, out, indent=2)
PY
birch edge compare ../reference/trace.json ../candidate/trace.json ../limits.json --strict
```

Inspect status, offending frame and step, peak errors, comparisons, deadline misses and p50/p95/p99. With `--strict`, unresolved or mismatched results exit 3. Invalid input exits 2. For diagnosis, repeat `infer-onnx` into a new directory with `--optimization disabled`. Check the result on new examples and the actual target before adopting a setting.

Each frame triggers a fresh prediction of the whole chunk. The timings include preprocessing, prediction and postprocessing. They exclude file I/O, model startup, sensors, communication and controller delay. Measure those separately together with jitter, memory, temperature, power constraints, sustained throughput and failure recovery.

## Check the task separately

For the locally trained PushT example, try matched simulator starts with both implementations and a stationary control. Here each policy consumes the predicted chunk before observing again. The simulator scores actual block overlap. These two tests answer different questions.

```sh
python evaluations/pusht_transfer.py "$MODEL" ../export --expected "$DIGEST" \
  --train-groups ../partitions/train.groups.json --seeds 69101 69102 69103 69104 69105 69106 69107 69108
birch compare-pusht ../weights ../alternatives --threads 2 \
  --seeds 69101 69102 69103 69104 69105 69106 69107 69108
birch verify-pusht ../alternatives
```

Our [recorded trial](validation.md#training-and-edge-replay) rejected the new candidate despite numerical agreement. A deployment review must also establish independent acceptance, legacy behavior, local operating authority, a monitored fallback and a tested rollback. None of these commands activates a real robot.
