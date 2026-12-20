# Record and review a demonstration

## Respond to an episode request

First recover the current project and check the [clock evidence](timing.md) before asking the user to demonstrate anything. Give a small table of the task-relevant signals with status, evidence and next check. Include the robot or base, measured state, actual gripper feedback if applicable, every required camera, target actions, clocks, demonstration mode, recorder and storage. Use “unverified” without fresh evidence. Do not inherit green indicators from an example, yesterday's session or a model description.

If the goal or mode is still open, ask in the user's language. For example, “Welche Aufgabe soll der Roboter lernen, und wie möchtest du sie vorführen?” Offer a few methods relevant to this hardware. Use [teleoperation](teleoperation.md) before planning a live pilot.

## Establish a recording contract

- Identify a start, end and independent outcome. Distinguish failure, correction, intervention, observation loss, unknown outcome and deliberate discard. Establish consent and a private storage location.
- Name the prediction instant and the target horizon in both samples and milliseconds. Compare the latest available input with the issued command, measured position and actual gripper feedback. For next-step forecasting at 20 Hz the nominal lead is 50 ms. Subtract sensing, transmission and inference delays before deciding whether the action could arrive on time. Record a missing measurement as unknown.
- Agree on per-stream names, shapes, units, conventions, expected rates, frame IDs, clock sources, maximum skew, duration and coverage targets. Derive tolerances from task speed and spatial error budget. For a moving feature a first-order timing contribution is speed times time error. Account separately for exposure, rolling shutter, transport, timestamp origin and geometry.
- Estimate disk use from representative encoded bytes times measured rates times duration and number of takes. Include container overhead, failed takes, a working copy and reserve. Measure encoding load on the intended host. Never make a controller depend on the recorder.
- Choose a native tool first. Use rosbag2 for full ROS fidelity, a verified LeRobot integration for its target schema or the companion for a local observation-only pilot. Inspect third-party recording code for motion side effects. Preserve raw source files.

## Optional local companion

Use the [GitHub package](https://github.com/Exokern/birch) only when installed or explicitly authorized. The commands below operate in a local terminal. Replace uppercase paths with actual approved paths. The session link is private. Never paste its key into the project, chat or a support ticket.

| Command | Effect |
| --- | --- |
| `birch demo --project NEW_DIR --lang de` | Open a two-camera simulation without devices |
| `birch preflight PROFILE --template NEW.json` | Identify clock checks before requesting a demonstration |
| `birch plan PROFILE --episodes 10 --seconds 20 --storage DIRECTORY` | Check the required signals. Add `--pilot FILE.mcap` for an encoded size estimate |
| `birch survey BAG` | Inspect message types, rates and gaps in an offline bag |
| `birch import-lines PROFILE INPUT.jsonl NEW.mcap --source-id ID` | Preserve a single original demonstration in MCAP |
| `birch inspect PROFILE CAPTURE.mcap` | Read a native take and recompute the signal audit offline |
| `birch review PROJECT CAPTURE.mcap --sha256 DIGEST --decision keep` | Index a reviewed take using the digest from inspect. Use `failed` or `discard` as appropriate |
| `birch import-rosbag PROFILE TOPICS BAG NEW.mcap` | Offline ROS 2 conversion with the rosbag extra. Select one episode using header times with `--from-ns` and exclusive `--until-ns` |
| `birch replay PROJECT PROFILE CAPTURE.mcap` | View an existing native MCAP with its original profile and record a reviewed copy |
| `birch observe PROJECT PROFILE --stdin` | Read a continuous JSON Lines pipe from a separately reviewed observer |
| `birch observe PROJECT PROFILE --ros2 TOPICS` | Subscribe in a prepared ROS 2 environment to explicitly named, approved signals only |
| `birch outcome PROJECT 000001` | Verify a separate result measurement when the profile defines an acceptance criterion |

Follow the [local recording guide](https://github.com/Exokern/birch/blob/main/docs/recording.md) for the line protocol, examples and outcome records. Include `--timing SESSION.json` on a verified observation or import. If preflight remains incomplete, explicitly label permitted diagnostic work.

For setup use [project history](evidence.md). Profiles for a [hand-guided pilot](../assets/hand-guided.json) and a [mobile base](../assets/mobile.json) with [example topics](../assets/mobile-topics.json) are unverified templates. Replace every assumption. Keep unknown clocks and absent actions explicit. Use the vendor's actual joint units and finger calibration. Never change a profile merely to obtain a pass.

## Review the pilot before scaling

Check repeated or missing frames, gaps, order, rates, overlap, calibration, action origin, time skew and visible task phases. Compare multiple independent events across streams using the [clock checklist](timing.md). The preview refresh is decimated. The final audit uses all recorded samples. A zero timestamp difference cannot establish exposure simultaneity.

When grip closure is absent, report what was saved, which signal is missing, and the smallest countercheck. Look for a state channel, request channel, stale sample, slow polling, reversed convention or threshold problem in the existing evidence. Avoid recommending another large recording series until the cause and the action representation are resolved. Save useful failures separately and continue to [dataset inspection](learning.md). A discarded take remains in local history and is excluded from export.
