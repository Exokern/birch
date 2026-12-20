# Evidence and limits

These results describe software, supplied files and simulation. No physical robot, camera, interlock, enclosure, hand-guidance mode or real-time controller was tested. BIRCH does not authorize commissioning. Robot model names below identify inputs and examples. A new device needs its own evidence.

## What was checked

| Question | Check and result |
| --- | --- |
| Can someone begin without a robot? | The browser exercise played a simulated transfer, reviewed the two views, saved episodes and tracked coverage. [Browser checks](../tests/browser/recorder.test.mjs) |
| Can state and images flow through the actual local service? | The generated 3 s [loopback test](evidence/recorder.json) saved 301 state samples, 301 actions and 91 frames per 640 × 480 camera. No take was selected until the latch measurement arrived. |
| Are camera and robot timestamps sufficiently close? | In the [synthetic pulse test](recording.md#check-the-timestamps) 3 ms observed offset became an 18.5 ms estimate with uncertainties. An 8 ms requirement failed. No physical clock was verified. |
| What if a configuration changes? | [Matched checks](engineering.md#a-camera-has-changed) retain a valid remap and flag a missing input. Stored project dependencies can reopen affected claims. |
| Does an endpoint flag prove success? | Two false positives and one missing reading in the [mirrored latch fixture](engineering.md#two-parts-one-endpoint). A separate [MuJoCo experiment](learning.md) rejected two of 20 simulated attempts. |
| Is a new algorithm necessary? | The geometric baseline and learned trajectory both placed 8/8 parts. A measured position correction reversed a specific 0/8 failure on the same starts. [Recovery](evidence/recovery.json) |
| Will a model transfer to a second robot? | No transfer claim. A [static reach study](evidence/reach.json) found poses with a 100 mm tool offset in two public models, FR5 and UR5. The far target had no witness. No mesh, collision, cable, dynamic or trajectory check was performed. |
| Are two dataset formats independent? | A [raw YAM comparison](../examples/learning/audit.json) preserved 200 paired originals. A source conflict excluded 302 rows in the declared-owner experiment. |
| Will a learned action predictor solve its task? | The newly fitted PushT policies failed their task tests. Some existing checkpoints succeeded. See below. |

### ROS and external integrations

- In [three nonoverlapping segments](evidence/ros.json) of the pinned [SO-100 simulation recording](https://huggingface.co/datasets/hanminhyeong/so100-rosbag2-mcap-lerobot-v3-reference/tree/c9ba5e7965e51ffc6b74da357bb16b30cd3ab659) each segment contained 134 JointState observations, 40 front images and 40 wrist images. There was no suitable timestamped action stream. Start at 1700000000000000000 ns and increase by 30 s per segment. Each window is 3 s. [Run the import](recording.md#ros-2).
- A [Gazebo mobile recording](https://github.com/KITTIYOJIANG/ros2_nav/tree/714748530db0f84b0d49a5fca2114183f9a9d0c5/demo/real_nav2_gazebo_20260606_220310/real_nav2_bag_manual) yielded 1,906 odometry samples at 29.412 Hz. The unstamped Twist did not establish action issue times. Use `birch survey BAG` and `birch import-rosbag examples/ros/mobile.json examples/ros/mobile-topics.json BAG NEW.mcap` on a permitted copy. The source recording is outside this distribution.
- ROS 2 Jazzy, rclpy, Cyclone DDS on loopback and ros2-snapshot 0.1.0 were used with synthetic publishers. The tests covered 15 state/target pairs, received image messages, a saved graph and an alternate binding. See [subscribers](../tests/test_ros_loopback.py) and [camera trace](../tests/test_ros_trace.py). This proves local message handling only.
- A [Robot Skill Spec example](../examples/manifest/robot_skill.yaml) passed the [validator at this revision](https://github.com/Exokern/robot-skill-spec/tree/776f7b6c5260832467d77882a2176f3a8a76f103). The [driver index](https://github.com/Exokern/awesome-ros2-robot-drivers/tree/f2ebe9c36071b51ff456647ba2ce07645c8c1826) provided candidate records for searches including UR5e. These are metadata checks. A missing catalog result leaves alternatives open.

## Offline learning

[Reproduction commands](learning.md#reproduce-the-public-data-experiments) · [Metrics, media checks, group splits and checkpoint digests](evidence/learning.json) · [Pinned inputs](../evaluations/samples.json)

Train and holdout membership were identical across the two fitted methods for each applicable dataset. The state-only ridge model predicts one action one tick ahead. The compact ACT policy receives state and images and predicts four future actions. The training mean and last-command predictor are re-scored on the same targets as each method. Persistence has extra information from the preceding command. Lower errors are better. Compare only within a row because metrics, sampled frames and horizons differ.

| Dataset and method | Train / held-out groups | Metric | Fitted | Train mean | Last command |
| --- | ---: | --- | ---: | ---: | ---: |
| YAM joint, ridge | 160 / 40 | Mean scaled RMSE | 0.1467 | 0.9711 | 0.0443 |
| SO-101, ridge | 40 / 10 | Mean scaled RMSE | 0.0892 | 1.0234 | 0.0151 |
| SO-101, ACT, 40 updates | 40 / 10 | Scaled MAE | 0.7604 | 0.9003 | 0.0117 |
| PushT public, ridge | 165 / 41 | Mean scaled RMSE | 0.2809 | 0.9920 | 0.0975 |
| PushT public, ACT, 200 updates | 165 / 41 | Scaled MAE | 0.3044 | 0.8060 | 0.1515 |
| PushT teaching run, ridge | 7 / 2 | Mean scaled RMSE | 0.3052 | 0.9086 | 0.1139 |
| PushT teaching run, ACT, 20 updates | 7 / 2 | Scaled MAE | 0.5688 | 0.8605 | 0.1963 |

The visual experiments evaluated 32, 128 and 16 sampled windows respectively, with possible repeated starting indices. Both short PushT training runs failed closed-loop evaluation. The public-data student completed 0/10 trials at seeds 17860–17869. The teaching student completed 0/3 at 71203–71205. A next-step forecast was queued one tick before use. A hold control also scored zero. These local experiments do not establish the limits of an architecture. Repeated use of a holdout makes it development data.

## Matched PushT comparison

Existing checkpoints used their supplied action conventions. Each policy started at the same 30 resets, seeds 27100 through 27129, with a maximum of 300 steps. Success required peak T-block overlap **strictly above 95%**. Peak coverage gives no retention guarantee. Model task scores and latency are separate. A 100 ms threshold is one simulated 10 Hz interval.

| Checkpoint | By step 150 | By step 300 | Calls over 100 ms | Slowest call |
| --- | ---: | ---: | ---: | ---: |
| Hold position | 0/30 | 0/30 | n/a | n/a |
| [ACT](https://huggingface.co/aadarshram/act_pusht) | 0/30 | 0/30 | 0 / 9,000 | 39.4 ms |
| [VQ-BeT](https://huggingface.co/lerobot/vqbet_pusht) | 5/30 | 14/30 | 6 / 7,264 | 162.9 ms |
| [Diffusion](https://huggingface.co/lerobot/diffusion_pusht) | 9/30 | 20/30 | 827 / 6,517 | 8,603.6 ms |

Diffusion solved the most trials. None met both a positive success requirement and a strict 100 ms limit on every observed call. ACT also produced 26 clipped actions. Latency was measured on a shared Apple Silicon CPU with three Torch threads, outside a real-time loop. Chunk caching means one expensive call can alternate with cheap calls. Results can vary with hardware, package versions and load. This comparison concerns these specific checkpoints.

[Model revisions and SHA-256 hashes](../src/exokern_birch/assets/pusht.json) · [Timing](evidence/latency.json) · [Replay by seed](evidence/pusht.json)

To reproduce in a fresh source checkout use Bash or Zsh and a new simulation environment. Review model terms and disk use first. The default pair downloads about 365 MB with `--fetch`. Diffusion adds roughly 1.05 GB. Omit `--fetch` if the pinned weights are already available.

```sh
UV_PROJECT_ENVIRONMENT=.venv-comparison uv sync --locked --no-editable --python 3.13 --extra learning --extra pusht --extra diffusion
. .venv-comparison/bin/activate
birch compare-pusht ../weights ../pair --fetch --seeds {27100..27129} --threads 3
for start in 27100 27105 27110 27115 27120 27125; do
  birch compare-pusht ../weights "../diff-$start" --policies diffusion_pusht --fetch --seeds "$start" "$((start+1))" "$((start+2))" "$((start+3))" "$((start+4))" --threads 3
done
birch verify-pusht ../pair ../diff-{27100,27105,27110,27115,27120,27125}
```

The release check reset the simulation and replayed **150 MCAP captures and 40,781 steps**, comparing every stored state, image and task decision. Hold controls occurred in both collections and counted once per seed. Diffusion captures originated in the pre-rename build. Their replay used BIRCH. Replay checks outcomes from recorded actions. It cannot prove which model generated an action or reproduce inference times. Keep these evaluation recordings separate from demonstration collection.

## Assistant behavior

A small pre-release blind exercise compared the same underlying model, prompt, tools and inputs with and without the skill. Each run had a six-minute or 14-shell-call ceiling. A separate reviewer scored anonymized answers using a [12-point rubric](../evaluations/rubric.md). Without the skill the result was 11/12 using seven calls. With it the result was 12/12 using ten calls. The difference was explicit recognition that actual gripper feedback was missing. Neither answer specified the action forecast horizon. Subsequent guidance and dataset checks address this. One paired exercise cannot establish average benefit. Use [the fixture generator](../evaluations/prepare.py) and fresh cases for replication.

The [brand swap test](../tests/test_selection.py) covers reuse, a narrow adapter and no passing option. It verifies the deterministic comparison code. Agent behavior under an unbiased supplier search needs separate review.

## Installation and environments

Core software was exercised on macOS with Python 3.11 through 3.14. Optional dependencies were tested in specific environments. Use Python 3.13 for the documented learning examples. A distribution being present is weaker evidence than a functional check. Run `birch doctor` and review the versions and warnings.

- Keep capture and simulation in separate environments. Use the source checkout and `uv sync --locked` as shown above for PushT. Gym PushT 0.1.8 and LeRobot 0.7.1 request overlapping distributions. The [project settings](../pyproject.toml) retain one provider each, `pygame-ce` and `opencv-python-headless`. See [LeRobot's pygame exclusion](https://github.com/huggingface/lerobot/blob/main/pyproject.toml) and [OpenCV packaging guidance](https://pypi.org/project/opencv-python-headless/).
- Standard package checkers still report Gym PushT's two distribution names, `pygame` and `opencv-python`, as missing. Check `birch doctor` and verify an actual simulator run. Installing the duplicate packages can overwrite their shared modules. A wheel installer alone does not apply the project's uv exclusions. On macOS the learning extras pin the tested headless OpenCV 4.11.0.86. The 4.13 and 4.14 wheels produced duplicate AVFAudio and SDL class warnings when loaded with PyAV and pygame-ce. Keep these optional environments off acquisition machines.
- Recorded simulation versions include gym-pusht 0.1.8, pymunk 6.11.1, LeRobot 0.7.1, Torch 2.15.0, Diffusers 0.39.0, MuJoCo 3.17.0 and NumPy 2.5.5. The comparison was executed offline after fetching the pinned weights. Use fresh outputs and retain the installed package list per run.
- The optional camera adapter read a local generated video. Compatibility with any physical camera or controller, other operating systems, GPU training, remote billing, production response times and physical deployment remain unverified.

[Test instructions](../CONTRIBUTING.md) · [Security](../SECURITY.md) · [Home](../README.md)
