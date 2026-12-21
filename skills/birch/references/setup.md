# Put the skill to work

Run commands on the authorized machine, in the user's project or a private working directory. Keep the installed skill read-only. Give the user the next result in ordinary language. An operator who asks to learn a task should not have to design a JSON schema, pick a model or run the test suite.

## Choose the smallest useful installation

1. For an idea, document or photograph, start the engineering work directly. For [project memory](evidence.md) and [offline checks](checks.md), the scripts in this skill need only Python 3.11 or later. If the host cannot run programs, prepare portable files and mark execution pending.
2. Check the project for an existing approved recorder, simulator or training environment. Keep a working integration if it meets the task. For the optional companion check the resolved executable, `birch --version` and `birch doctor`. Inspect the simulation audit. Package versions establish software availability only. Use a small functional test for the selected task.
3. When installation and downloads are authorized, use an isolated environment in a new directory outside the skill. A tested choice is Python 3.13. Prefer a verified release artifact or reviewed commit. Use the [GitHub release](https://github.com/Exokern/birch/releases/tag/v1.0.1) for the exact wheel and SHA256SUMS. Here is a source install with [uv](https://docs.astral.sh/uv/).

```sh
uv venv --python 3.13 .venv
uv pip install --python .venv "exokern-birch @ git+https://github.com/Exokern/birch.git@v1.0.1"
.venv/bin/birch doctor
```

Use the equivalent executable in `.venv\Scripts` on Windows. For optional dependencies, use e.g. `exokern-birch[simulation] @ git+https://github.com/Exokern/birch.git@v1.0.1`. Check dependency resolution, disk and OS support before adding large packages. Keep ROS in an environment with a matching Python ABI and working `rclpy`. Confirm that offline model loading works before handling private information. Do not update a robot's operating environment in place.

| Need | Extra or existing environment |
| --- | --- |
| Project memory, time checks, MCAP, recorded demo, JSON Lines recorder | Core package |
| Real ROS 2 subscription | Approved local ROS environment with rclpy and required message types |
| Offline ROS bags, snapshots | `rosbag` |
| Explicit local camera, host receipt timestamps only | `camera` |
| Model reach check | `kinematics` |
| MuJoCo learning exercise | `simulation` |
| Numerical baseline, media verification | `baseline`, `vision` |
| LeRobot export and ACT | `learning` with Python 3.12+ |
| PushT evaluation | `learning,pusht`, optionally `diffusion` with Python 3.12+ |

Keep PushT in its own simulation environment. Use [the locked source installation](https://github.com/Exokern/birch/blob/v1.0.1/docs/validation.md#matched-pusht-comparison) for PushT. The package managers for standalone wheels can install conflicting providers of `pygame` and `cv2`. Review `birch doctor` notes and test the actual simulator. Use a separate clean environment with just one [OpenCV distribution](https://pypi.org/project/opencv-python-headless/) for camera work.

## First hands-on result with no lab

Run `birch demo --project NEW_DIRECTORY --lang de` for a German two-camera walkthrough, or use `--lang en`. Let a full transfer finish before saving. Explain the distinction between observed grip closure and a successful placement. The example loops a single original demonstration. Saving it twice adds no independent coverage.

For a complete simulation run use `birch practice ANOTHER_NEW_DIRECTORY --lang de`, inspect `REPORT.md` and run `birch practice ANOTHER_NEW_DIRECTORY --verify`. Compare the simple geometric procedure and both fitted approaches on the same held-out starts. To investigate a miss use `birch practice ANOTHER_NEW_DIRECTORY --render attempt.mcap --trial 1 --method nearest` and `birch replay ANOTHER_NEW_DIRECTORY attempt.mcap`. Use a fresh output name for each rendering. No physical outcome follows from this exercise.

For a counterexample use `birch practice ANOTHER_NEW_DIRECTORY --stress`. This runs 216 trials with fixed object poses and changes only the perceived X and Y coordinates. Check whether the tool reaches its target while the part misses the fixture. Render such a case with `--trial`, `--method` and `--offset-mm DX DY` from the report alongside `--render`.

For a real project return to [onboarding](onboarding.md) or [recording](recording.md). Never carry over the demo configuration. The companion keeps data on its host. An AI host may transmit prompts and tool results. Check the host and data policy before sharing raw files, tokens or identifiable images.
