# Put the skill to work

Run commands on the authorized machine, in the user's project or a private working directory. Keep the installed skill read-only. Give the user the next result in ordinary language. An operator who asks to learn a task should not have to design a JSON schema, pick a model or run the test suite.

## Decide in the conversation

1. Is this a new robot, a running project or a first experiment with no hardware? Inspect the existing setup before asking. For an unknown physical robot go directly to [onboarding](onboarding.md). For a broken system diagnose the last change. Both can start without installing learning or simulation software.
2. Inspect the authorized workspace, available executables and prior project record. Keep the existing working environment and benchmark. When there is a choice, offer one recommendation with its reason and a short alternative. A user can pick a different tool, bring an existing stack, mix tools or work without a simulator. A tool outside this list is welcome.
3. Ask only what changes the next technical decision, for example whether the task needs accurate contact, robot middleware, rendered images or many parallel learning environments. Do not turn this into a survey. Never infer cloud approval from a preference. Recheck assumptions after a change.

Use the helper as evidence for this conversation. In the host, run it non-interactively. The optional companion spells the same command as `birch setup`. The terminal wizard is for a user who requests it.

```sh
python -I scripts/choose.py --goal simulate --workspace PROJECT_SOURCE
python -I scripts/choose.py --goal train --project PROJECT --sim mujoco --learning lerobot
python -I scripts/choose.py --guided --lang de
```

The bounded scan reads nested manifests, model declarations, datasets and Nav2 configuration. Check skipped paths, active versions and overrides. A declared view or station alone says nothing about live images or a reachable goal. Use `--probe` only inside a reviewed local environment to test the selected MuJoCo or Newton backend and/or a LeRobot snapshot. The CPU physics checks compare one sphere in free fall with an analytic result at two step sizes. Newton can compile and cache local Warp kernels. This does not launch Isaac Sim or Isaac Lab. Confirm the actual adapter and original task with a separate trial. Use `--save` with an existing project to record selected choices, or `--sim auto --save` to clear a simulator preference. The log holds preferences only. Preserve test evidence separately through [project memory](evidence.md).

| Need | Initial candidate | Evidence to seek |
| --- | --- | --- |
| A lightweight local physics experiment or contact mechanics | [MuJoCo](https://mujoco.readthedocs.io/en/stable/overview.html) | Verify contact, timestep and a known failure on a small scene |
| A ROS 2 mobile robot with sensors | [Gazebo](https://gazebosim.org/docs/latest/ros2_overview/) | Test distribution compatibility, bridge, frames and simulation time |
| Synthetic images and rendering | [Isaac Sim](https://docs.isaacsim.omniverse.nvidia.com/latest/installation/requirements.html) | Check actual OS, GPU, driver, memory, license and supported renderer |
| Parallel simulation and reinforcement learning | [Isaac Lab](https://isaac-sim.github.io/IsaacLab/main/source/setup/installation/binaries_installation.html) | Check the exact version and task. Lab 3 can use Newton without full Isaac Sim. A Lab 2 environment needs its supported Isaac Sim combination |
| Imitation from recorded examples or existing policies | [LeRobot](https://huggingface.co/docs/lerobot/simulation) | Check data and policy versions, action semantics, processors, reset and step interface |

A local GPU marked unverified still needs investigation. If a project uses a different renderer, physics engine or approved cluster, preserve it until a comparison justifies switching. When stacking tools, verify the mapping at the boundary. CPU-only recording and offline analysis may suffice.

## A missing local tool

Reuse a working installation first. `python -I scripts/integrate.py mujoco NEW_DIRECTORY` previews a pinned installation and its test. The other choices are `mcap`, `rerun`, `foxglove` and `hugging-face`. Review the wheels, destination and platform. When installation is authorized, rerun the same command with `--approve PLAN_SHA256` from that plan. It creates a separate environment, tests one operation and records the result. An isolated environment still has host permissions. A successful tool test leaves project compatibility open. Use the project's actual inputs next.

## Choose the smallest useful installation

1. For an idea, document or photograph, start the engineering work directly. For [project memory](evidence.md) and [offline checks](checks.md), the scripts in this skill need only Python 3.11 or later. If the host cannot run programs, prepare portable files and mark execution pending.
2. Check the project for an existing approved recorder, simulator or training environment. Keep a working integration if it meets the task. For the optional companion check the resolved executable, `birch --version` and `birch doctor`. Inspect the simulation audit. Package versions establish software availability only. Use a small functional test for the selected task.
3. When installation and downloads are authorized, use an isolated environment in a new directory outside the skill. A tested choice is Python 3.13. Prefer a verified release artifact or reviewed commit. Use the [GitHub release](https://github.com/Exokern/birch/releases/tag/v1.10.0) for the exact wheel and SHA256SUMS. Here is a source install with [uv](https://docs.astral.sh/uv/).

```sh
uv venv --python 3.13 .venv
uv pip install --python .venv "exokern-birch @ git+https://github.com/Exokern/birch.git@v1.10.0"
.venv/bin/birch doctor
```

Use the equivalent executable in `.venv\Scripts` on Windows. For optional dependencies, use e.g. `exokern-birch[simulation] @ git+https://github.com/Exokern/birch.git@v1.10.0`. Check dependency resolution, disk and OS support before adding large packages. Keep ROS in an environment with a matching Python ABI and working `rclpy`. Confirm that offline model loading works before handling private information. Do not update a robot's operating environment in place.

| Need | Extra or existing environment |
| --- | --- |
| Project memory, time checks, MCAP, recorded demo, JSON Lines recorder | Core package |
| Real ROS 2 subscription | Approved local ROS environment with rclpy and required message types |
| Offline ROS bags, snapshots | `rosbag` |
| Explicit local camera, host receipt timestamps only | `camera` |
| Model reach check | `kinematics` |
| MuJoCo learning exercise | `simulation` |
| Standalone [Newton](https://github.com/newton-physics/newton) CPU test | `newton` with Warp. Test with `birch setup --goal simulate --sim newton --probe` |
| Numerical baseline, media verification | `baseline`, `vision` |
| LeRobot export and ACT | `learning` with Python 3.12+ |
| Native upstream ACT training | `learning,native` with Python 3.12+ |
| Existing local LeRobot ACT checkpoint | `learning` with Python 3.12+ |
| Export a compatible ACT network to ONNX | `learning,conversion` with Python 3.12+ |
| Replay a trusted exported bundle on CPU | `edge` or the standalone policy skill with NumPy and ONNX Runtime |
| Replay local PushT recordings without weights | [Locked replay group](evaluation.md#replay-a-lerobot-evaluation) |
| PushT evaluation | `learning,pusht`, optionally `diffusion` with Python 3.12+ |

Keep PushT in its own simulation environment. Use [the locked source installation](https://github.com/Exokern/birch/blob/v1.10.0/docs/validation.md#matched-pusht-comparison) for PushT. The package managers for standalone wheels can install conflicting providers of `pygame` and `cv2`. Review `birch doctor` notes and test the actual simulator. Use a separate clean environment with just one [OpenCV distribution](https://pypi.org/project/opencv-python-headless/) for camera work.

## First hands-on result with no lab

Run `birch demo --project NEW_DIRECTORY --lang de` for a German two-camera walkthrough, or use `--lang en`. Let a full transfer finish before saving. Explain the distinction between observed grip closure and a successful placement. The example loops a single original demonstration. Saving it twice adds no independent coverage.

For a complete simulation run use `birch practice ANOTHER_NEW_DIRECTORY --lang de`, inspect `REPORT.md` and run `birch practice ANOTHER_NEW_DIRECTORY --verify`. Compare the simple geometric procedure and both fitted approaches on the same held-out starts. To investigate a miss use `birch practice ANOTHER_NEW_DIRECTORY --render attempt.mcap --trial 1 --method nearest` and `birch replay ANOTHER_NEW_DIRECTORY attempt.mcap`. Use a fresh output name for each rendering. No physical outcome follows from this exercise.

For a counterexample use `birch practice ANOTHER_NEW_DIRECTORY --stress`. This runs 216 trials with fixed object poses and changes only the perceived X and Y coordinates. Check whether the tool reaches its target while the part misses the fixture. Render such a case with `--trial`, `--method` and `--offset-mm DX DY` from the report alongside `--render`.

For a real project return to [onboarding](onboarding.md) or [recording](recording.md). Never carry over the demo configuration. The companion keeps data on its host. An AI host may transmit prompts and tool results. Check the host and data policy before sharing raw files, tokens or identifiable images.
