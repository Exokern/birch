# From LeRobot training to an edge computer

Start with the artifact you have. For a Hub URL, [check the repository type and preview the download](../skills/birch/references/deployment.md#resolve-a-hub-reference). If you already have a standard ACT checkpoint, skip training. If you have demonstrations, first confirm clock alignment, action meaning and independent success labels. An edge experiment needs an explicit target, runtime, budget and rollback plan. This walkthrough ends at offline replay and a closed-loop **simulation**. No device receives commands.

## Choose a path

| What you have | What to do first |
| --- | --- |
| Hugging Face repository ID | Identify dataset versus model, exact revision, license and files. Use a permitted local copy. A Hub login on one machine tells you nothing about another |
| LeRobot v3 data | Review a pilot, group by original recording and inspect the actual observations, actions and clocks. See [learning](learning.md) |
| Standard LeRobot ACT directory | Inspect processors, normalization, weights and input contract. Use the checkpoint directly with the [native prediction path](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/inference/policy_runner.py) |
| Compact BIRCH `train-act` run | Run `birch evaluate-act DATASET RUN` with its original preprocessing and next-step targets. The standard checkpoint adapter below has a different contract |
| Another architecture, GPU or accelerator | Use a reviewed exporter and native runtime for that model and target. Adapt the recorded trace comparison where appropriate |

A reviewed local model is required. Do not execute repository code, pickle files or untrusted networks. Use a new, isolated environment. Some model formats can allocate substantial memory even during inspection. Review licenses before downloading or moving weights and data.

## Prepare one environment

From the release checkout, use Python 3.13, [uv](https://docs.astral.sh/uv/) and a POSIX shell. The native training extra adds Accelerate. Keep simulation separate from live data acquisition. See [dependency details](validation.md#installation-and-environments).

```sh
UV_PROJECT_ENVIRONMENT=.venv-act uv sync --locked --no-editable --python 3.13 \
  --extra learning --extra native --extra conversion --extra edge --extra pusht
. .venv-act/bin/activate
birch doctor
```

For the example, generate `../lessons` with the [PushT collection and export commands](learning.md#collect-teach-and-test-in-pusht) using `../weights`. Those commands can download public models. Stay in the environment above. For an existing local copy, proceed offline.

```sh
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2
birch dataset ../lessons --images
birch split-lerobot ../lessons ../partitions --holdout 2
```

The splitter uses [LeRobot dataset tools](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/datasets/dataset_tools.py) and writes separate `train` and `holdout` directories. With no BIRCH provenance, provide a verified `--groups` file mapping each episode number to its original source ID, for example `{"0":"session-a","1":"session-a","2":"session-b"}`. Select `--view NAME` for a multi-view mapping. Group by the strongest source of dependence, such as session, part or operator. Avoid splitting two representations of one demonstration.

Keep `manifest.json`, both group maps and the original alignment records. A new local LeRobot directory may label its own rows as train. Its role here comes from the outer partition manifest. Verify IDs, frame counts, state and action statistics, units, image coverage, camera mapping and task semantics. The numeric checks cannot certify camera timing or independence. Keep the holdout away from training, normalization and tuning.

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

## Record and convert

1. Freeze tolerances before conversion. The [example limits](../examples/policy/limits.json) use 0.001 world pixels per axis, at least 20 observations and no measured calls over 100 ms. These are diagnostic thresholds for one simulation. Select appropriate units, tolerances and deadlines for the actual project.
2. Review the [small model mapping](../examples/policy/native-pusht.json). Verify state order, units, action direction, camera identity, dimensions, time base, processor state and prediction horizon. Do not repurpose pixel coordinates as joint targets.
3. Keep raw frames private. Omit `--save-inputs` for an inspection without retained replay inputs. For a window, use `--start 0 --frames 32` inside one episode. `--all-episodes` resets the policy and starts a separate input audit per episode, up to 10,000 observations.

```sh
birch edge inspect "$MODEL"
birch infer "$MODEL" "$DATA" "$MAP" ../reference --all-episodes --save-inputs
birch export-onnx "$MODEL" "$MAP" ../export > ../export-report.json
DIGEST=$(python -c 'import json; print(json.load(open("../export-report.json"))["artifact_sha256"])')
```

Inspect the report, model identity, per-episode input checks and bundle. The [PyTorch exporter](https://docs.pytorch.org/docs/stable/onnx_export.html) is used for a restricted ACT path with fixed shapes and reviewed mean/std processors. Preserve the reviewed digest separately. The digest pins the bundle description, model hash, mappings and normalization. Check it independently after any copy. BIRCH removes PyTorch stack traces and graph documentation before hashing the export. Inspect the remaining model, feature names and contract for private details before sharing.

## Replay on the selected computer

For a first comparison run locally. With permission, transfer the reviewed bundle and private replay inputs to a separate target and use the **original** digest there. The standalone [CPU runner](../skills/robot-policy-deployment/scripts/edge_runtime.py) works with its adjacent `edge.py`, NumPy and [ONNX Runtime](https://onnxruntime.ai/docs/api/python/api_summary.html). Torch is unnecessary on this target. The optional companion offers the equivalent command below.

```sh
birch infer-onnx ../export ../reference/inputs ../candidate --expected "$DIGEST" --threads 2
```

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
