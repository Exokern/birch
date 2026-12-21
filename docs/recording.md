# Recording and review

An episode is one attempt, including the approach, action and outcome. Use the site's approved recorder when it preserves all required signals. The BIRCH companion offers a local browser interface, native MCAP and adapters for selected ROS 2 or JSON Lines observations. It never instructs a controller. Start with [the demo](../README.md#try-the-recorder-without-a-robot) to learn the controls.

## Decide whether a series is possible

1. Recover the [project record](../skills/birch-robotics-engineer/references/evidence.md). Confirm the task, independent success signal and authorized [demonstration method](../skills/birch-robotics-engineer/references/teleoperation.md). For a connector, an independent latch reading can catch a failed insertion after an apparently correct movement.
2. Trace state, action, gripper and each camera to its source. Check driver versions, frames, units, sampling rates and calibration. A hand-guided path can have positions without any issued target. A commanded jaw position cannot establish actual closure.
3. Check clocks **before collecting training examples**. Inspect the approved drivers, logs, hardware timestamp fields and available reference pulse records. Ask for missing evidence. Use a passive diagnostic pilot when needed. A repeated label such as `shared` or a small difference between timestamps does not settle the question.
4. Fill a [profile](../skills/birch-robotics-engineer/assets/hand-guided.json) from verified values. The example has unknown timing and no action labels. It intentionally cannot qualify for training. A [mobile profile](../skills/birch-robotics-engineer/assets/mobile.json) illustrates a different channel layout. Use `purpose` of `evaluation` to keep test episodes separate. The [profile definition](../src/exokern_birch/streams.py) governs permitted fields and limits.

## Check the timestamps

A common clock is sufficient only with known sampling semantics and enough accuracy. Separate clocks can be usable if an upstream conversion to one timeline has been measured and documented. Include mapping, timestamp quantization and exposure uncertainty in the budget. At 0.25 m/s, 8 ms corresponds to 2 mm of travel before other error sources.

Try this generated pulse example in a checkout with the companion active. It requires no camera, robot or network.

```sh
python examples/timing/pilot.py ../pilot
birch sync-events ../pilot/pilot.mcap examples/timing/detector.json ../pilot/events.json
birch preflight ../pilot/profile.json --timing ../pilot/events.json
```

The example uses 100 Hz state and 50 Hz images. It matches three nonperiodic rising edges in a state channel and an image region. The largest observed difference is 3 ms. Including half the two sampling intervals and the stated uncertainties gives 18.5 ms. The 8 ms tolerance fails. Repeat in a new directory with `--drop-pulse` on the generator and the detector rejects the incomplete evidence. Changing the **synthetic** budget with `--budget-ms 25` illustrates a different task. Keep the real tolerance tied to the process.

The next example tests how long the evidence covers. It uses a second simulated profile with a 25 ms tolerance.

```sh
python examples/timing/pilot.py ../window --budget-ms 25
birch sync-events ../window/pilot.mcap examples/timing/detector.json ../window/events.json
birch plan ../window/profile.json --timing ../window/events.json --episodes 1 --seconds 1
birch plan ../window/profile.json --timing ../window/events.json --episodes 5 --seconds 1
```

One second fits after the final reference at 2.195 s. Five seconds would finish at 7.195 s, beyond expiry at 5 s. The second plan reports `timing_window_short`. Both still need a representative recording for the storage plan. A forecast excludes pauses and failed attempts. It cannot guarantee that a future recording will pass.

For a real profile, `birch preflight PROFILE --template NEW.json` creates an incomplete sheet. Use the [clock checklist](../skills/birch-robotics-engineer/references/timing.md) to complete it from the actual session. Use independently identifiable events, separate from any events used to estimate a mapping. Retain raw logs. Never substitute the fixture values. A validated profile and evidence file alone cannot authenticate hardware, a clock lock or which devices captured the reference.

- Use `birch preflight PROFILE --timing SESSION.json`. Check `session`, `issues`, `pairs`, expiry and `bound_ms`. A zero exit code means the check ran. Unknown or contradictory evidence leaves the series open.
- In `plan`, read `timing` for the proposed session and `pilot_audit.timing` for the old recording. Passing an old file alone never establishes current alignment. Without live samples `observed_skew_ms` stays null. Compare `timing_window` with the intended duration. A `drift_budget` issue calls for renewed synchronization evidence. Recheck at actual start and during breaks.
- The budget combines the worst pairwise reference offset, declared uncertainties, extrapolation using endpoint drift and the observed sampling skew. Clock resets, frequency changes, intermittent lock loss and nonlinear drift require fresh checks. This estimate gives no hard real-time guarantee.
- Use the same evidence with `plan`, `observe` or the corresponding import. Live start also checks recent samples, rates, gaps and overlap. Reference times later than the current samples block a series. Until the checks pass, only **Record diagnostic** is available with a fresh state signal. A diagnostic take stays ineligible. Watch for changes throughout the run. Inspect the full saved take.
- Evidence captured today cannot establish the clock history of an older recording. For archived data without timing evidence, report **unverified** even if every frame decodes and all presentation times look consistent.

## Plan space and connect the data

Commands use placeholders for local paths. Create a separate private project, for example `birch project init ../cell --id cell-a --goal "Verify latch"`. Use a project created with `--demo` for simulations. Simulated and physical projects stay separate.

```sh
birch plan PROFILE --episodes 40 --seconds 20 --pilot PILOT.mcap --storage PROJECT --timing SESSION.json
```

Read `review` and `storage`. The projection uses a representative file, duration, extra attempts, copies and a disk reserve. The default allows 20% extra attempts and two copies. Measure again with different images. Budget separately for derived datasets, video conversion and checkpoints. Missing evidence stays visible. Omit unavailable optional parameters for an initial inventory.

### A local process or vendor SDK

Run a separately reviewed, read-only producer on the lab computer. Pass one UTF-8 JSON object per line. The following illustrates a two-value state with a distinct two-value target. Adapt the profile to the signal contract. Each stream has strictly increasing integer nanoseconds. Preserve the source time.

```json
{"stream":"state","t_ns":1010000000,"values":[0.21,0.052]}
{"stream":"action","t_ns":1012000000,"values":[0.23,0.049]}
```

Use `camera.NAME`, `t_ns` and `data_base64` with a complete base64-encoded JPEG or PNG in place of `values` for images. Use the declared width and height. Limit each line to 24 MiB. Keep diagnostics on stderr. Never include credentials. A continuous stream supports `YOUR_REVIEWED_PRODUCER | birch observe PROJECT PROFILE --stdin --timing SESSION.json`. For a finite recording use

```sh
birch import-lines PROFILE take.jsonl take.mcap --source-id original-17 --timing SESSION.json
birch inspect take.mcap
```

Use the same source ID for alternate encodings of the same take. An explicitly selected local camera can supply `--camera wrist=0` with `--stdin` and the `camera` extra. The direct adapter uses host receipt times and requires `clock` set to `unknown`. Use it only for authorized diagnosis. For precise exposure times prefer an actual stamped camera interface.

### ROS 2

The `rosbag` extra supports offline inspection. This example uses a small public simulation fixture. Check the [source catalog](../evaluations/samples.json) and omit `--fetch` to preview required files before any download.

```sh
python evaluations/fetch_samples.py so100 --fetch ../samples
bag=../samples/ros-bags/fixture/rosbag2_so100_sim/rosbag2_so100_sim.mcap
birch survey "$bag"
birch import-rosbag examples/ros/so100.json examples/ros/so100-topics.json "$bag" ../segment.mcap --from-ns 1700000000000000000 --until-ns 1700000003000000000
birch inspect ../segment.mcap
```

This segment has two cameras and robot state. It lacks a timestamped target and verified gripper feedback. Survey rates summarize recorded intervals. Conversion uses header time with an inclusive start and exclusive end. Keep the original bag for unsupported signals. A native BIRCH MCAP embeds the profile. A ROS MCAP needs conversion first.

Live observation requires an approved ROS environment with matching Python, `rclpy` and message definitions. Check the ROS domain and discovery scope before connecting. Use `birch observe PROJECT PROFILE --ros2 TOPICS --timing SESSION.json`. Supply one [absolute topic and expected frame per stream](../skills/birch-robotics-engineer/assets/mobile-topics.json). Accepted types include JointState positions, Odometry, TwistStamped, Image (rgb8, bgr8, mono8) and CompressedImage. The clock meaning still depends on the publisher. An unstamped Twist has no issue time to import. The subscriber does not send control messages.

## Save a take and check the outcome

Use the private loopback link. Select **Start recording**, **Stop**, then review the capture. Keep a useful failure as failed. A discarded record remains in local history and out of export. **Episodes** shows recorded images, traces and measurements. **Coverage** shows variation based on recorded labels. Treat the reduced-rate preview separately from the stored samples.

Ctrl+C in the terminal stops the local service. If a take was in progress, reopen the same project with its original mode and profile to review it. The interrupted take remains outside training. Stopping the recorder has no effect on an operating robot.

Use `birch replay PROJECT CAPTURE.mcap` for interactive review or register a file offline after inspecting the exact digest.

```sh
birch inspect CAPTURE.mcap
birch review PROJECT CAPTURE.mcap --sha256 DIGEST --decision keep
birch audit PROJECT
```

Use `--tag position=rear-left` only if declared in the profile and observed. Review missing signals, gripper transitions, stale inputs, variant coverage, repeated sources, activity and any changed project evidence. State that a recording was saved separately from reporting whether the task succeeded.

When a profile requires an independent criterion, store the real measurement as `PROJECT/evidence/outcomes/000001.json` for episode `000001`. Take the SHA-256 from the **saved episode**, which can differ from its source. Example shape only, with placeholders to replace from the independent system.

```json
{
  "episode":"000001",
  "capture_sha256":"REPLACE_WITH_SAVED_EPISODE_DIGEST",
  "signal":"fixture_latch",
  "unit":"binary",
  "observed_by":"fixture_reader",
  "value":1
}
```

Run `birch outcome PROJECT 000001` and repeat `birch audit PROJECT`. The check binds a reported value to the capture and the declared criterion. It cannot establish that the observer is independent or trustworthy. Never manufacture a passing value. Without a reading the result stays pending. Export uses a new audit.

For an end-to-end check without devices, run `python evaluations/recorder_trial.py`. It generates state, commands, two camera streams and a separate result in a temporary project. The [recorded run](evidence/recorder.json) selected zero takes before the outcome and one after it.

[Train and evaluate](learning.md) · [Data handling](../SECURITY.md) · [Home](../README.md)
