# Teach a simulated arm to lift a cube

Build a working policy from scratch on a CPU. You get a local BIRCH project with the recordings, a portable ONNX model and a measurement for each test start. The arm must lift the cube with both fingers and carry it to the goal. The test ends before release.

## Run it

Use a full checkout containing this directory, Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). Run this from the repository root with a new destination.

```sh
python3 -I examples/fetch/run.py --allow-downloads ../fetch-demo
```

The flag lets uv fetch Python 3.13.12 and the pinned wheels for three temporary environments. Omit it to use only the uv cache. The example uses synthetic data, needs no GPU or account and has no robot connection. The checked runs took about a minute on one ARM64 Mac and its Ubuntu guest. First downloads depend on the network.

A good run prints `400/400 strict passes` and the model location. To check the recorded files and recalculate the scores later, use only Python.

```sh
python3 -I examples/fetch/run.py --verify ../fetch-demo
```

This checks the files against the project history. It leaves the simulator and model untouched. To repeat the experiment, use the first command with a new directory. To explore a result in an agent, open the generated project and ask BIRCH which trial had the largest final error and whether the idle control could pass.

## What the project contains

| Under `evidence/` | What to inspect |
| --- | --- |
| `training.json`, `demos.npy` | 250 starts, 8 already solved. Each retained episode has 50 rows of seed, step, 25 observations, 3 goal coordinates and 4 applied actions. |
| `fit.json` | Error against the teacher's actions and a separate export check on all 12,100 frames. |
| `policy/` | An 8,665-byte ONNX graph, a standalone runner, runtime dependencies and one input/output pair. |
| `protocol.json`, `measurements.json`, `result.json` | Start conditions, each measurement and the pass count for each height. |

To try the exported model on a second computer, copy just `policy/`. Keep the `model_sha256` value from the original `fit.json` separately. Inside the copied directory, replace `EXPECTED_SHA256` with that value and run

```sh
uv run --no-project --isolated --no-build --python 3.13.12 --with-requirements runtime.txt python -IB infer.py EXPECTED_SHA256 < input.jsonl
```

Compare the four numbers with `output.jsonl`. This checks one inference. The full run checks complete trajectories. The runner checks the model digest and rejects environments with the simulator or training libraries installed. Only run files from a trusted source.

## How the checks work

1. [Record](simulate.py) in [FetchPickAndPlace-v4](https://robotics.farama.org/envs/fetch/pick_and_place/). A scripted teacher uses a different torso height on alternate starts, 50 or 80 mm. A revised arm posture preserves the gripper pose and velocity at each height. The teacher limits the finger and descent commands before recording.
2. [Fit and export](fit.py) a linear map for each of the 50 steps from relative positions and height features. SciPy fits the actual applied actions. The [ONNX checker](https://onnx.ai/onnx/api/checker.html) validates the graph. Every exported prediction must agree with the fitted model within 0.0001 per action component.
3. [Run the export](infer.py) with [ONNX Runtime](https://onnxruntime.ai/docs/api/python/api_summary.html) in its own process. The simulator supplies the current observation and goal at each step. Evaluation uses 100 distinct starts outside training, repeated at 39.6, 56.1, 72.6 and 105.6 mm.
4. Check contact at every 2 ms [MuJoCo step](https://mujoco.readthedocs.io/en/stable/programming/simulation.html). For at least 20 consecutive samples the entire cube must clear the table without table contact, with positive normal force from both fingers. Check nine joint ranges at reset and after each of 1,000 integration steps. Only floor/base, cube/table and cube/finger contacts are expected.
5. Replay the commands using the simulator's original stepping function and compare every input observation. Check both the reported final distance and the cube geometry recomputed at 2 seconds. Each must be under 50 mm. Repeat from the same start with zero actions.

[Acceptance](run.py) requires at least 80 of 100 passes at **each** height and at least 70% of its 51 elevated goals. Any joint violation, unexpected contact, incomplete motion check or idle hit prevents acceptance.

These [published starts](../../docs/evidence/fetch-motion.json) reproduce a known experiment. Use fresh starts to evaluate a new method. The [measurements](../../docs/evidence/fetch-rebuild.json) include both exports on both systems. They cover simulated state inputs and a specific reset. Physical transfer, release and stable placement remain untested.
