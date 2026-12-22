# Contributing to BIRCH

Start with a task and an observable result. Include a small failing input, the current behavior, the proposed change and an independent countercheck. Prefer a configuration or a narrow adapter when an existing tool solves most of the problem. For a new integration, identify the upstream version, license, data handling and maintenance burden. Include evidence from a second configuration when claiming generality.

Keep real machine and customer data out of this repository. Use synthetic fixtures or public data with traceable terms. Put third-party links, exact revisions, sizes and content hashes in a manifest. Make network access opt-in. Describe whether each result was calculated, simulated, observed on a test bench or observed during operation. Never require access to a real device for the default tests.

## Local checks

From a fresh checkout, with Git, Python and [uv](https://docs.astral.sh/uv/), run

```sh
uv venv --python 3.13 .venv
uv pip install --python .venv ".[test]"
. .venv/bin/activate
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
python evaluations/recorder_trial.py
```

The package is installed as a copy. Reinstall after code changes. Each portable skill lives under `skills/NAME`. Keep each folder usable on its own with the shipped fixtures and notices. The wheel packages the same guides, scripts and templates. Use `gh skill publish skills --dry-run` with a recent GitHub CLI to check discovery.

For a test of the actual archive, run `uv build`. Install the wheel into a fresh environment and run the suite from the checkout. Inspect the skipped cases. Optional tests require the appropriate extras, local sample files or dedicated environments. See [setup](skills/birch-robotics-engineer/references/setup.md) and [observed version combinations](docs/validation.md#installation-and-environments).

Bump the version in `pyproject.toml` and `skills/.claude-plugin/plugin.json` together. Update the install commands in [the install guide](docs/install.md). A stale manifest can [keep Claude Code on the previous version](docs/validation.md#claude-code-plugin-update). The packaging script checks the two versions before writing any ZIP.

For portable release files, start from a clean export of the reviewed commit and run `python evaluations/package_skills.py NEW_DIRECTORY`. It creates one ZIP per skill, a combined archive and a new-project ZIP. Check both hidden skill folders and the two host instructions in the latter. Check the contents and license notices against the tagged checkout and verify the downloaded distribution files against `SHA256SUMS`.

After tagging, test the public install command in an empty temporary Git project. Compare the installed `github-tree-sha` with `git rev-parse TAG:skills/birch-robotics-engineer` using the release tag. With the corresponding companion, run `birch skills stage Exokern/robot-check NEW_REVIEW_DIRECTORY` outside any active skill path. Check the source URL, revision, path and review status. A direct installation and an isolated review exercise different code paths.

## Browser

With the installed `birch` command on PATH, Node.js 22 and Chrome available locally, run

```sh
npm ci --prefix tests/browser
PLAYWRIGHT_CHANNEL=chrome npm test --prefix tests/browser
```

The two flows create temporary local projects. They exercise both interface languages, episode decisions, replay, diagnostic-only recording, keyboard access and automated accessibility checks. To use Playwright's own Chromium, install that browser and omit `PLAYWRIGHT_CHANNEL`. These checks cover selected screens and require a browser installation.

## Integration checks

- Use `".[test,rosbag,simulation,newton,camera,kinematics,baseline,vision]"` to exercise more local adapters. A generated video tests camera input without opening hardware. The optional simulation renderer needs a working graphics context.
- Use `".[test,learning]"` in an isolated environment with `TEST_ACT=1` for CPU training, reloading and continuation. See [the learning experiments](docs/learning.md) for the optional PushT simulator and model checks. Use the absolute model root for `PUSHT_MODELS` and `PUSHT_DIFFUSION` after downloading and verifying the relevant checkpoints. `PUSHT_ROOT` expects `samples/lerobot` and an associated `policy/push-act` run.
- For standard checkpoint replay and conversion, combine `learning`, `native`, `pusht`, `conversion` and `edge` via the [locked environment](docs/edge.md). Set `REPLAY_DATA` to the local nine-episode PushT export, `TEST_ONNX=1` and `PUSHT_MODELS` to the approved model root. Set `PORTABLE_PYTHON` to a separate interpreter containing NumPy and ONNX Runtime without the companion or training packages. This enables actual isolated export, replay and rollback checks. Install `diffusion` separately in the simulation environment when required. Use an isolated `HF_HOME` and set `HF_HUB_OFFLINE=1` after approved downloads.
- Run each standalone checker from its skill folder and from the installed wheel. Include a clearly failing counterexample. For a new task, verify the example manifest, the referenced files and the user-facing search. No task fixture may be used to claim live access or physical acceptance.
- Set `YAM_DIR` to a verified directory containing the `yam`, `pusht`, `so100` and `so101` samples for the public-data tests. Use `python evaluations/fetch_samples.py yam pusht so100 so101` to review sources and sizes. Add `--fetch LOCAL_DIR` only for authorized downloads.
- Run the DDS tests only on a development machine isolated from robot networks. Use a matching ROS 2 installation with Cyclone DDS, rclpy, message packages, the `rosbag` extra and an unused local ROS domain. The tests create synthetic publishers. On a host with loopback interface `lo`, use the following configuration. On macOS substitute `lo0` for `lo`. Verify the interface and local discovery before running.

```sh
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export CYCLONEDDS_URI='<CycloneDDS><Domain><General><Interfaces><NetworkInterface name="lo"/></Interfaces><AllowMulticast>false</AllowMulticast></General></Domain></CycloneDDS>'
EXOKERN_TEST_LOCAL_ROS=1 python -m unittest discover -s tests -p 'test_ros*.py' -v
```

For skill evaluation, generate unfamiliar tickets with `python evaluations/prepare.py NEW_DIRECTORY`, keep [the rubric](evaluations/rubric.md) separate and compare matched runs. Never use a hardware success claim to describe a model, software or manifest check.

## Submitting a change

Use a small pull request describing who benefits, how to reproduce the result, the baseline, any new dependencies and remaining limits. Keep new behavior vendor-neutral. Include failure and regression cases. Contributions are submitted under the repository's [Apache-2.0 license](LICENSE). Keep third-party attribution intact. Use [private reporting](SECURITY.md) for security concerns.
