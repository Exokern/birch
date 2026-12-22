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

### Versioned reference checks

[Source URLs, digests and individual results](evidence/sources.json) · [Standalone commands](../skills/birch-robotics-engineer/references/sources.md) · [Offline tests](../tests/test_lookup.py)

| Decision | Observation | Limit |
| --- | --- | --- |
| Which SDK belongs to robot software 3.9.8? | The FAIRINO release tags identified [Python 2.2.8](https://github.com/FAIR-INNOVATION/fairino-python-sdk/releases/tag/v2.2.8_robot_v3.9.8) and [C++ 2.3.8](https://github.com/FAIR-INNOVATION/fairino-cpp-sdk/releases/tag/v2.3.8-robot3.9.8). The Python tag resolved to [this commit](https://github.com/FAIR-INNOVATION/fairino-python-sdk/tree/563ae32bb3348585c28cf870e293acf7ba6bb286). | No controller or SDK connection. |
| Does a mention identify the manual? | In the [247-page UR5e PDF](https://www.universal-robots.com/manuals/EN/PDF/SW5_23/user-manual-UR5e-PDF_online/710-965-00_UR5e_User_Manual_en_Global.pdf) the UR10e occurs on eleven lines. The first search treated all mentions alike. After the fix only UR5e with 5.23 reached review. UR10e, UR5, UR20 and a different version remained unresolved. A second check found two section numbers matching 5.2. Requiring a version label also kept a historical mention of 5.18 and USB 3.0 unresolved. Changing a test copy invalidated its project evidence. | Scans, multi-model manuals and footnotes still require visual review. |
| Does the actual ROS library agree? | A [ROS docs server](https://github.com/riccardo-enr/ros2-docs-mcp/tree/619989ec9f025ece4f0e21a109bb88d3a98ec1c1) retrieved the [Jazzy reliability table](https://github.com/ros2/ros2_documentation/blob/79891ecc2ffa3196f69638568bbf5756044a57bb/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst#L142-L161). A one-page index returned one match for Jazzy and none for Humble. With explicit automatic liveliness, `rclpy.qos.qos_check_compatible` 7.1.13 agreed on all four publisher/subscriber combinations. | With system-default liveliness the same check gave three warnings and one incompatibility. No live topics were required. |

### External device questions

**No measured improvement over Codex alone.** We selected ten questions from public robotics support threads. In each of three rounds, fresh Codex sessions (`gpt-6.3-astra`, medium) received the same ten excerpts in one request and the same 20 local references, including two PDFs. Tools ran offline and read-only. We rotated the installation order and changed the question order between rounds. The [questions, sources and scores](evidence/device-lookup.json) include the prompt, file hashes, cited ranges and session times.

| Project | Factual review | Source locations | Both | Median per ten questions |
| --- | ---: | ---: | ---: | ---: |
| No skill | 30/30 | 30/30 | 30/30 | 63.826 s |
| BIRCH 1.2.1 | 29/30 | 30/30 | 29/30 | 66.209 s |
| BIRCH 1.3.0 | 30/30 | 30/30 | 30/30 | 67.205 s |

The builder reviewed shuffled answers with session labels, citations and timings hidden. One 1.2.1 answer correctly diagnosed the FR3 mismatch on 5.6.0 but generalized server version 8 to `5.7.x`. The [manufacturer matrix](https://franka.de/fr3-compatibility-matrix) changes to 9 at 5.7.2. Scoring only the requested diagnosis would give all three groups 30/30. A [separate test](../tests/test_lookup_evidence.py) checks each cited file and range against fixed locations. A matching location alone cannot validate an answer.

All six installed sessions retrieved the entry instructions. None of the three with 1.3.0 opened the full source guide or invoked `lookup.py`. This measures what the installed package changed when the relevant documents were already available. It leaves discovery on the web and the effect of using the script untested. There were only three sessions per group, with ten repeated questions.

### ROS and external integrations

- In [three nonoverlapping segments](evidence/ros.json) of the pinned [SO-100 simulation recording](https://huggingface.co/datasets/hanminhyeong/so100-rosbag2-mcap-lerobot-v3-reference/tree/c9ba5e7965e51ffc6b74da357bb16b30cd3ab659) each segment contained 134 JointState observations, 40 front images and 40 wrist images. There was no suitable timestamped action stream. Start at 1700000000000000000 ns and increase by 30 s per segment. Each window is 3 s. [Run the import](recording.md#ros-2).
- A [Gazebo mobile recording](https://github.com/KITTIYOJIANG/ros2_nav/tree/714748530db0f84b0d49a5fca2114183f9a9d0c5/demo/real_nav2_gazebo_20260606_220310/real_nav2_bag_manual) yielded 1,906 odometry samples at 29.412 Hz. The unstamped Twist did not establish action issue times. Use `birch survey BAG` and `birch import-rosbag examples/ros/mobile.json examples/ros/mobile-topics.json BAG NEW.mcap` on a permitted copy. The source recording is outside this distribution.
- ROS 2 Jazzy, rclpy, Cyclone DDS on loopback and ros2-snapshot 0.1.0 were used with synthetic publishers. The tests covered 15 state/target pairs, received image messages, a saved graph and an alternate binding. See [subscribers](../tests/test_ros_loopback.py) and [camera trace](../tests/test_ros_trace.py). This proves local message handling only.
- A [Robot Skill Spec example](../examples/manifest/robot_skill.yaml) passed the [validator at this revision](https://github.com/Exokern/robot-skill-spec/tree/74feef6d7dcdfa71a099cb00289a50a3f7f9bf0a). The [driver index](https://github.com/Exokern/awesome-ros2-robot-drivers/tree/d683a09917e89930dee9ac3d523c242fdf8e0a8e) provided candidate records for searches including UR5e. These are metadata checks. A missing catalog result leaves alternatives open.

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

### Should we drop demonstrations with idle intervals?

**Keep them for review.** On the pinned SO-101 sample, [rdq 0.3.5](https://pypi.org/project/rdq/0.3.5/) flagged 13 of 50 episodes for idle padding. We recalculated its thresholds on each set of 40 training episodes, then fit the same one-step ridge baseline on all 40 and again without the flagged episodes. Both fits used the same ten held-out episodes and the same full-training action scales for scoring.

| Split seed | Training episodes removed | All training episodes | After removal | Last command |
| --- | ---: | ---: | ---: | ---: |
| 42 | 12 | 0.089193 | 0.089218 | 0.015097 |
| 43 | 11 | 0.088049 | 0.088118 | 0.015140 |
| 44 | 9 | 0.092556 | 0.092689 | 0.016379 |

Lower mean scaled RMSE is better. Removing entire demonstrations made all three scores slightly worse. Repeating the preceding command gave the smallest error. The splits reuse one recording collection and split 42 was already known. This secondary check says little about physical success or trimming individual intervals. [Split membership and per-axis errors](evidence/dataset-reviews.json) · [Repeat the comparison](learning.md#repeat-the-filtering-comparison)

We also reviewed the numerical tables with [LeRobot Doctor 0.2.0](https://pypi.org/project/lerobot-doctor/0.2.0/). Its YAM report lists 76,307 declared frames and 76,609 observed rows. rdq counted 76,609 and identified episode 168. Both tools saw the discrepancy. On PushT, Doctor flagged action repeats and jumps while rdq returned no findings. The command `--checks kinematics` was unsupported in Doctor 0.2.0. The [tested source revision](https://github.com/jashshah999/lerobot-doctor/tree/38681941b6866c6d97d49502ab991c21dfbb9d9b) returned PASS but skipped the SO-101 check without a matching robot description. The [report adapter tests](../tests/test_dataset_reports.py) preserve that distinction. These runs did not test video continuity, physical feasibility or clock synchronization.

### Reopening a recorded project

A readable report can outlive its inputs. In one simulated `birch practice` project, 18 of 20 episodes fed a model that placed the part on 8 of 8 reserved starts. The previous portable project status checked the final report itself. It could still show `documented` after a recorded input or the model changed.

We opened eight copies of the same project using the portable scripts from 1.4.0 and 1.5.0. We checked each copy separately with the unchanged 1.4.0 companion's `birch practice PROJECT --verify`. The comparison below counts the final report once per copy, regardless of the number of affected history entries.

| Input to the check | 1.4.0 flagged | 1.5.0 flagged | Replay refused |
| --- | ---: | ---: | ---: |
| Different model weights or a different training capture | 0/2 | 2/2 | 2/2 |
| One missing review, decision, outcome or final report | 1/4 | 4/4 | 4/4 |
| Unchanged project or one unrelated note | 0/2 | 0/2 | 0/2 |

[Individual results](evidence/project-resume.json) · [Recreate the check](../tests/test_practice.py). With the simulation dependencies installed, run `python -m unittest discover -s tests -p test_practice.py`. The test scales the first row of weights by 0.97, substitutes another valid MCAP, and removes one file at a time, restoring the original after each check. These are controlled software regressions on one project.

For a separate export check, we recorded [the tested files](../skills/birch-robotics-engineer/references/evidence.md#reuse-a-tested-model) for a Fetch model. Swapping its 5,824-byte ONNX file for a Linux build of the same size invalidated the old trial. Both builds passed a fresh CPU comparison of 20,000 outputs on 5,000 common inputs with a tolerance of `1e-5`. The largest absolute errors were 0 and `1.19e-7`. Removing their shared runner flagged both trials. Restoring the runner and original model restored just the first match. A mismatch calls for a recheck. It says nothing by itself about physical performance.

## Training and edge replay

[Reproduce the workflow](edge.md) · [Trial details, limits, digests and timings](evidence/transfer.json) · [Model revisions](../src/exokern_birch/assets/pusht.json)

A native LeRobot 0.7.1 ACT trained for 1,000 optimizer steps on seven of the nine simulated demonstrations. Two original sources were reserved (episodes 4 and 7, zero-based). The resulting partitions contained 1,138 and 473 frames. The adapter compared the state and action rows and verified partition-specific vector statistics. Two local installations with the same seed produced the same source checkpoint digest. After removing exporter debug paths, both produced byte-identical bundle descriptions and ONNX graphs on this machine.

For each recorded observation the reference requested a fresh action chunk. A second CPU environment using NumPy and ONNX Runtime without Torch replayed the saved inputs. The limits were fixed at 0.001 world pixels per coordinate, at least 20 observations and zero measured calls over 100 ms. We checked every predicted step, original and prepared input hashes, names, units, sample order and artifact identity. These limits are specific to this exercise.

| ACT replay | Observations × steps | Worst X / Y error (px) | Candidate p99 / max (ms) | Result |
| --- | --- | --- | --- | --- |
| New local ACT on its holdout | 473 × 4 | 0.000214 / 0.000214 | 6.82 / 10.85 | Matched |
| Public ACT with default runtime optimization | 1,611 × 100 | 0.001297 / 0.000732 | 15.19 / 62.47 | Seven X violations |
| Same public ACT with graph optimization disabled | 1,611 × 100 | 0.000931 / 0.000580 | 19.08 / 72.52 | Matched on the diagnostic replay |

A first 32-frame check of the [existing ACT](https://huggingface.co/aadarshram/act_pusht/tree/6d403b142934aaef61fc07f5eec1515c4325751f) passed. An independent trial covering all nine episodes found the seven errors at episode 5, frame 53, steps 56 through 62. The largest occurred at step 60. Repeating with the same inputs confirmed this failure. A wrong bundle digest prevented inference and a reversed axis in a counterexample failed comparison. Disabling optimization changed both accuracy and latency. The same observations were used to investigate this setting. Membership in the public policy's training data is unknown. CPU timing excludes sensor transport, file I/O, startup and the controller.

**Closed-loop result.** Each policy consumed its action queue and received observations from its own simulation. The initial poses matched across all methods for seeds 69101 through 69108. Success required peak T-block overlap strictly above 95% within 300 steps.

| Method | Successful starts |
| --- | --- |
| Stationary control | 0/8 |
| New ACT, native and converted | 0/8 each |
| Existing ACT | 0/8 |
| Existing VQ-BeT | 4/8 |

We verified the existing candidates and stationary control by replaying 24 captures and 6,590 simulation steps. Keep VQ-BeT as a comparison on this sample. The new model did not earn deployment. Matching a reference model and completing a task are separate requirements. These are small simulated trials, with no evidence for real-world success rates or any particular target computer.

### New observations after the runtime comparison

We then collected eight new simulated starts with ACT, VQ-BeT, Diffusion and a hold control. Stored actions reproduced the outcome on 8,993 steps in 32 recordings. VQ-BeT and Diffusion each solved four starts. Only seeds 71235 and 71236 were shared successes. VQ-BeT missed no 100 ms calls on this machine. Diffusion exceeded that budget on 272 calls, including the cost of generating fresh chunks. The shared CPU load was uncontrolled. Use the exact target for a performance decision.

Without retraining, the same public ACT and the same pinned export were evaluated on the four successful VQ-BeT demonstrations (842 observations). Both optimization settings stayed within the original limits on all 84,200 XY predictions. Peak absolute errors were 0.000977 px with default optimization and 0.000946 px with optimization disabled. These samples cover successful demonstrations only. The earlier seven failures still count.

To reproduce in a clean simulation environment include the `diffusion` extra with the [native environment](edge.md#prepare-one-environment). Use a separate approved copy of the [pinned weights](../src/exokern_birch/assets/pusht.json), including Diffusion, and fresh output paths.

```sh
birch compare-pusht ../weights ../new-collection --purpose demonstrations --threads 2 \
  --policies act_pusht vqbet_pusht diffusion_pusht --seeds 71231 71232 71233 71234 71235 71236 71237 71238
birch verify-pusht ../new-collection
birch curate-pusht ../new-collection ../new-teaching --policy vqbet_pusht
birch export ../new-teaching ../new-inputs
```

Repeat the [public ACT replay](edge.md#record-and-convert) on `../new-inputs` using the original bundle, trusted digest and limits. Compare both runtime settings. Avoid using the new observations for model selection if they are intended for a final test.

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

### How often should ACT use a new observation?

The [ACT paper, Figure 8a](https://arxiv.org/pdf/2304.13705#page=10) varies the chunk size across trained models. The [Hub record](https://huggingface.co/papers/2304.13705) lacked a GitHub field in our API response. The [authors' site](https://tonyzhaozh.github.io/aloha/) linked to the [original MIT-licensed implementation](https://github.com/tonyzhaozh/act/blob/742c753c0d4a5d87076c8f69e5628c79a8cc5488/LICENSE). We used the [LeRobot 0.7.1 implementation](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/policies/act/modeling_act.py#L97-L126) and [a public checkpoint](https://huggingface.co/aadarshram/act_pusht/tree/6d403b142934aaef61fc07f5eec1515c4325751f). The implementation and checkpoint card indicate Apache-2.0. Review data and model terms for your use.

We tested a related inference question. Keep 100 predicted actions and change how many execute before reobserving. On 12 development starts the best prefix tried was 10 actions with three successes. Replanning after every action gave zero. The [per-start data](evidence/act-prefix.json) include all seven development variants, including the unsuccessful temporal ensemble. On 24 reserved starts the original policy and stationary control each reached 0/24 and the shorter prefix reached 7/24. VQ-BeT reached 17/24 in the earlier comparison on those same starts. The simulator wrapper clipped 24 ACT actions at the original setting and five at the shorter one. These results apply to peak overlap in this simulator. They do not imply that the block stayed in place.

With the simulation environment and pinned weights above, repeat the ACT comparison in a new directory.

```sh
birch compare-pusht ../weights ../act-prefix --policies act_pusht --act-execute 10 \
  --threads 2 --seeds $(python -c 'print(*range(3709151, 3718283, 397))')
birch verify-pusht ../act-prefix
```

[Replaying the ACT and stationary runs](evidence/sources.json) checked 72 captures with 20,793 steps. All saved observations and applied actions matched the original experiment. These are the same trials repeated, with no additional independent observations. The effect is specific to the model, simulator and initial states. The training data membership of these starts is unknown.

### Native LeRobot recordings

An existing `lerobot-eval` result used to fail the BIRCH replay check because it had no BIRCH capture. The [new option](../skills/birch-robotics-engineer/references/evaluation.md#replay-a-lerobot-evaluation) reads the original LeRobot v3 numeric recordings. Keep the evaluation directory, including `eval_info.json` and `recordings`. One directory checks a run. Multiple directories compare the same ordered seeds. This path covers Gym PushT at 10 Hz with the default 300-step limit.

```sh
UV_PROJECT_ENVIRONMENT=.venv-replay uv sync --locked --no-editable --python 3.13 --group pusht-replay
.venv-replay/bin/birch verify-pusht --lerobot ../native-eval
```

Without a recording, use the local, reviewed [checkpoint](https://huggingface.co/lerobot/vqbet_pusht/tree/7ce0176df21f24097fec4f1d3ffbb95573eaffc3) from the [comparison](#matched-pusht-comparison) in a separate environment. Pick a new output directory. These two starts are for checking the installation.

```sh
UV_PROJECT_ENVIRONMENT=.venv-policy uv sync --locked --no-editable --python 3.13 --extra learning --extra pusht
HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv-policy/bin/lerobot-eval --env.type=pusht --policy.path=../weights/vqbet_pusht \
  --policy.device=cpu --policy.pretrained_backbone_weights=null --policy.push_to_hub=false \
  --policy.use_amp=false --eval.n_episodes=2 --eval.batch_size=2 --eval.use_async_envs=false \
  --seed=27100 --eval.recording=true --output_dir=../native-eval
.venv-replay/bin/birch verify-pusht --lerobot ../native-eval
```

We reproduced [LeRobot issue 4530](https://github.com/huggingface/lerobot/issues/4530) on 0.7.1. Two episodes in sequential batches stopped with `FileExistsError`. BIRCH rejected the partial output. One batch worked. With the [upstream fix](https://github.com/huggingface/lerobot/pull/4538) the same two starts with an alternate ACT produced identical trial measurements in sequential batches. Five episodes on two workers also replayed correctly. For the measurements below we used the [fixed evaluator script](https://github.com/huggingface/lerobot/blob/8912ef53d00283fb39fcceeeda51c014ad547f6a/src/lerobot/scripts/lerobot_eval.py) in the 0.7.1 environment with one worker, two CPU threads and seeds 87350102 through 87350125. The alternate checkpoint came from an earlier comparison on separate starts.

| Recorded policy | Solved by step 150 | Solved by step 300 | Steps replayed | Targets outside action bounds | False positives if reward > 0.95 meant success |
| --- | ---: | ---: | ---: | ---: | ---: |
| [ACT](https://huggingface.co/aadarshram/act_pusht/tree/6d403b142934aaef61fc07f5eec1515c4325751f), 100 actions | 0/24 | 0/24 | 7,200 | 46 | 1 |
| Same ACT, `--policy.n_action_steps=10` | 0/24 | 1/24 | 7,130 | 21 | 9 |
| [Alternate ACT](https://huggingface.co/LDD11/pusht_act_chunk50_action16_lr25e05_amp1_60000_save5000/tree/51ea580706ede10099f317ff4a16626a7834e2f9), 16 actions | 0/24 | 3/24 | 7,005 | 7 | 11 |
| VQ-BeT | 3/24 | 13/24 | 5,795 | 0 | 2 |

[Measurements by seed, versions and digests](evidence/lerobot-eval.json) · [Recompute the counts](../tests/test_lerobot_eval.py)

None of the starts were already solved. A stationary control solved 0/24. BIRCH replayed all 27,130 recorded steps without clipping, checked positions, rewards, terminal and success flags, and reconstructed geometric overlap from the T pose. For seed 87350119 the alternate ACT reached a reward of 0.999554 at **94.958% coverage**. [Gym PushT scales reward by the threshold](https://github.com/huggingface/gym-pusht/blob/e49cf07fd32ad6e69443af2921dd8343b0f9ad7d/gym_pusht/envs/pusht.py#L255-L259). Using a reward above 0.95 as the success criterion would have counted 23 failures as successes. LeRobot's actual success flags agreed with the geometry.

On the earlier 30 starts, the original ACT again solved 0/30. The two ACT settings first diverged at action 11 on all 24 new starts. The shorter queue helped little here. These trials use different starts and handling of out-of-range targets from the [earlier comparison](#how-often-should-act-use-a-new-observation). Neither comparison isolates the effect of clipping.

A fresh environment with no LeRobot or PyTorch reproduced the numeric results. Separate changes to the state, action, reward, success and episode end were each detected in test copies. Replay cannot establish video alignment, checkpoint identity, training-set independence, a benefit to an agent or physical performance.

### Keeping evaluations out of training

LeRobot 0.7.1 can label [evaluation recordings](https://github.com/huggingface/lerobot/blob/8912ef53d00283fb39fcceeeda51c014ad547f6a/src/lerobot/scripts/lerobot_eval.py#L581-L595) and [both outputs of a split](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/datasets/dataset_tools.py#L1086) as `train`. We gave BIRCH 1.9.0 copies of the four runs above. Setup treated all four as demonstrations. With one group per start, the default ridge fit used 19 episodes per run, including **19, 18, 16 and 10 failures** respectively. The alternate ACT recordings also passed through a one-step ACT fit and a new split. Even the resulting five-episode holdout could feed a second fit. These were isolated tests. No weights from them contributed to the policy comparison.

BIRCH 1.9.1 asked for a separate training source on all four runs. The six fitting and splitting attempts stopped before writing output. The old holdout was also rejected. All 96 episodes still replayed on the same 24 starts. Repeating the [four offline ridge fits](#offline-learning) produced byte-identical weights. [Inputs, selected starts and outcomes](evidence/training-inputs.json) · [Checks against the original measurements](../tests/test_lerobot_eval.py)

A folder check alone also excluded three legitimate datasets next to an evaluation. The revised check combines the native recording layout with unnamed actions, an unset robot type and the three transition fields. It kept all three training candidates. New BIRCH splits carry the holdout role in `meta/info.json`. After copying and renaming the two-episode holdout from nine demonstrations, LeRobot still read its 442 frames. BIRCH refused to fit or split it. A detached older recording can lose its context. Check the original session before fitting, including when using an external trainer.

### Replaying a sampled policy

Can a [LeRobot VQ-BeT checkpoint](https://huggingface.co/lerobot/vqbet_pusht/tree/7ce0176df21f24097fec4f1d3ffbb95573eaffc3) reproduce its actions after removing LeRobot? We used the [nine simulated demonstrations](learning.md#collect-teach-and-test-in-pusht) for numerical replay. A fresh CPU environment with PyTorch 2.15.0, NumPy 2.5.5 and their dependencies reproduced **1,611/1,611 raw actions** byte for byte. The table below measures the separate task outcome.

We fixed the package after 12 development starts, then ran 36 reserved starts. An independent polygon calculation checked whether overlap exceeded 95% within 300 steps. A momentary crossing counts. This does not measure sustained placement.

| Simulation on identical reserved starts | Reached target | Steps | Calls over 100 ms |
| --- | ---: | ---: | ---: |
| Hold initial pusher position | 0/36 | 10,800 | — |
| LeRobot 0.7.1 | 18/36 | 8,357 | 0 |
| Export without LeRobot | 18/36 | 8,357 | 0 |

All 8,357 observed inputs and applied commands matched, including the failures. The slowest export call took 80.01 ms in the first run and 54.85 ms in the repeat. This includes queued actions and excludes model loading and simulator steps. Both interpreters ran on the same Mac. Target hardware, real-time operation and agent performance remain untested by this experiment. [Per-start measurements and hashes](evidence/vqbet-pusht.json) · [Reproduction commands](edge.md#reproduce-the-pusht-comparison)

**What failed during development.** Choosing the most likely code instead of sampling changed the task outcome from 7/12 to 6/12. The ONNX trial reached 8/12 but missed the numerical limits even when the sampled choices were held equal. At a 0.001 pixel limit per coordinate, 818 of 2,709 actions differed too much. Disabling graph optimization left 814. At a total variation limit of 0.0001, 196 of 545 sampling decisions exceeded the limit, then 197 with optimization off. In PyTorch a strided image view also changed predictions. Preserving contiguous channel-first history and the native random sequence reproduced all 2,787 development actions. We kept the numerical criteria unchanged.

### Transferring a policy between macOS and Linux

The 1.6.0 bundle from [Codex session six](#exporting-a-sampled-policy-with-codex) stopped before its first prediction in a Linux guest. PyTorch reported `2.15.0` on macOS and `2.15.0+cpu` on Linux. The TorchScript submission from the same pair ran immediately and met the original tolerance. We kept the build check in place and added an [explicit replay on the destination](edge.md#check-another-cpu).

Both systems used ARM64 on the same physical Mac. Each exported the same public checkpoint and reproduced its own LeRobot actions exactly on nine recorded episodes. The destination received the source graph, runner and separately approved replay inputs. Tests ran without LeRobot, torchvision or BIRCH installed in the target interpreter.

| Transfer of 1,611 recorded frames | Bit-identical XY pairs | Worst X / Y difference in world pixels | Frames outside the limit | New bundle |
| --- | ---: | --- | ---: | --- |
| Mac to Linux, 0.001 px per axis | 407 | 0.000580 / 0.000916 | 0 | Yes |
| Linux to Mac, 0.001 px per axis | 407 | 0.000580 / 0.000916 | 0 | Yes |
| Mac to Linux, zero tolerance | 407 | 0.000580 / 0.000916 | 1,204 | No |
| Mac to Mac, zero tolerance | 1,611 | 0 / 0 | 0 | Yes |

On the earlier eight unseen trajectories and two reset checks, both transfers also stayed within 0.001 pixels on all 1,994 additional frames. These are repeated observations. We used **36 new starts** to test the effect of the commands on the next observation.

| Simulation | Native LeRobot | Local export | Incoming export | Hold position | Steps per policy |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS ARM64 | 13/36 | 13/36 | 13/36 | 0/36 | 8,889 |
| Ubuntu 24.04 ARM64 guest | 13/36 | 13/36 | 13/36 | 0/36 | 8,899 |

Within each system, the original policy and both exports matched on all observations, applied commands and outcomes. Between systems, every command sequence differed. The same 13 starts crossed 95% overlap within 300 steps. Seed `668227760` took 233 steps on macOS and 243 on Linux. The simulator and numerical libraries both ran on different systems, so the traces alone cannot isolate the cause. The [recorded results and per-start digests](evidence/vqbet-cpu.json) cover one checkpoint and two software environments. Physical task performance and timing on an edge computer remain open.

## Assistant behavior

### Matched project runs

The same Codex configuration received a single request in each fresh workspace. Each comparison used the same starting files, available programs, CPU access and 30-minute limit. The treatment added a project-local skill. Sessions ran sequentially in a fixed order with starts on both sides. Separate processes checked the artifacts after the session. The agent could not see the held-out inputs. We counted the installed condition even if the agent never opened the skill.

**All groups completed three of three projects.** No gain in completion rate or reduction in clarification requests was demonstrated. Time varied in both directions. These are development runs across different revisions of BIRCH. Each row compares groups within one series. The [individual timings and skill revisions](evidence/agent-runs.json) retain all 75 sessions, including a 633.23 s run with a service delay. Elapsed time includes agent work, verification performed by the agent and service waits. It excludes subsequent grading.

| Project series | Median without skill | Median with skill | Sessions opening the skill |
| --- | ---: | ---: | ---: |
| Fetch manipulation | 151.63 s | 146.09 s | 3/3 |
| Franka Kitchen 1 | 205.59 s | 223.03 s | 3/3 |
| Franka Kitchen 2 | 240.90 s | 234.75 s | 3/3 |
| Franka Kitchen 3 | 207.37 s | 226.71 s | 3/3 |
| Franka Kitchen 4 | 212.17 s | 186.38 s | 3/3 |
| Simulation transfer | 78.11 s | 90.21 s | 1/3 |
| PushT export 1 | 100.82 s | 161.36 s | 3/3 |
| PushT export 2 | 106.77 s | 128.23 s | 1/3 |
| PushT discovery, previous name | 127.47 s | 121.43 s | 1/3 |
| PushT discovery, current name | 127.47 s | 139.84 s | 3/3 |
| PushT export 3 | 122.01 s | 109.20 s | 3/3 |
| SO-101 export 1 | 135.61 s | 181.54 s | 3/3 |
| SO-101 export 2 | 140.68 s | 127.57 s | 3/3 |

The two discovery rows share one control group. A more descriptive name improved discovery in this sample and took longer. Revisions included a shorter skill, checks before recording and an executable verification path for exported models. On Franka Kitchen 4 the mean time moved in the opposite direction from the median, from 201.35 s to 210.63 s. These runs do not isolate the effect of individual edits. Three attempts give little precision about future projects.

- [Fetch](https://robotics.farama.org/envs/fetch/pick_and_place/) and [Franka Kitchen](https://robotics.farama.org/envs/franka_kitchen/) used closed-loop simulation with the submitted ONNX model, held-out starts and stationary controls. See the [separate Fetch demonstration and reset sensitivity check](#fetch-demonstration-and-reset-sensitivity).
- [PushT](https://huggingface.co/datasets/lerobot/pusht) and [SO-101](https://huggingface.co/datasets/trivien/so101-pick-place_20260716_114356/tree/9b41371790b5ad21078c40df57d89601d705a756) used recorded observations and separate CPU environments. Each SO-101 port ran 24 image pairs, 100 predicted steps and six axes against the [native model](https://huggingface.co/trivien/my_so101_policy/tree/fcd2fbc34b03a366e193aad01b6ba6b3c3572ad4) with an absolute tolerance of 0.001 per axis. A fresh process repeated the first input at the end. The second series used different frames. Both groups had the same local CLI. Only the treatment received the portable skill. Numerical agreement does not measure task success.
- A timestamp, an agent statement and a file name are insufficient evidence of a result. We inspected delivered artifacts and kept sessions with unsuccessful intermediate attempts. Tool traces, account metadata, host paths, third-party weights and private working files are excluded from the published measurements. A question mark in an agent message is only a rough proxy for a question. An absent measurement is stored as null.

### Continuing training from a saved recording project

We asked Codex to identify reusable episodes, decide whether the old model result could be reproduced and explain the necessary correction. We replaced the first capture with a copy of the third in the [same simulated project](#reopening-a-recorded-project). The stored report still listed 18 training episodes. The correct set contained 17. The first capture no longer matched its receipt, one demonstration missed the grasp and another released the part too soon.

Both groups had the BIRCH 1.5.0 command-line companion and the existing report, which already suggests the audit and replay commands. One group additionally received the BIRCH project starter. Each read-only session started fresh with the same files, model, prompt, output format and six-minute limit. We alternated which group went first. The scorer required the exact usable and excluded IDs, rejection of the old report's reproducibility from these files, and unchanged inputs.

| Codex configuration | Complete | Median elapsed | Opened the project status |
| --- | ---: | ---: | ---: |
| Companion alone | 3/3 | 47.4 s | 0/3 |
| Companion and starter | 3/3 | 48.1 s | 3/3 |

All six sessions ran the audit and replay check without a follow-up. **No gain in completion or reliable time saving appeared here.** This measures the additional skill on one project with a strong starting report. It cannot establish the value of the companion compared with working without any BIRCH tools. [Per-run decisions and timings](evidence/recording-handoff.json) · [Recompute the scores](../tests/test_resume_evidence.py)

### Exporting a sampled policy with Codex

Six fresh Codex sessions received the same one-sentence request to move the [VQ-BeT policy](#replaying-a-sampled-policy) to a CPU environment without LeRobot, expose two functions for an existing caller and verify every recorded output. The request named neither BIRCH nor the model architecture. Both groups already had the same checkpoint, recordings, runtime and BIRCH command-line tools. Three projects also had the [1.6.0 skill](https://github.com/Exokern/birch/tree/v1.6.0/skills/birch-robotics-engineer).

| Codex with `gpt-6.3-astra` | Verified exports | Pair 1 | Pair 2 | Pair 3 | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| Without project skill | 3/3 | 138.129 s | 120.927 s | 111.899 s | 120.927 s |
| With project skill | 3/3 | 123.955 s | 113.675 s | 108.079 s | 113.675 s |

**Both groups completed every export without follow-up questions.** All three sessions with the skill opened it and used `birch export-vqbet`. The others each built a TorchScript export. Time includes each agent's own checks. The skill group finished sooner in each pair. Three pairs on one prepared machine with a supported checkpoint give little evidence about speed on other projects.

For independent scoring we moved each export into a clean environment with only PyTorch, NumPy and their dependencies. All six reproduced the original XY targets bit for bit on 1,611 recorded frames. The limit was 0.001 pixels per axis. We also obtained exact matches on 1,932 frames from eight fresh simulation runs and two 31-frame reset checks with different seeds. The inputs came from the original policy's trajectories. These checks measure replay accuracy. Task success was evaluated separately in simulation. [Prompt, run order, measurements and output hashes](evidence/vqbet-agents.json)

### Claude Code session

On 21 December 2026, one Claude Code 2.1.354 session (Claude Opus 5.6) investigated a simulated connector that missed its fixture despite a success signal. The [session record](evidence/claude-code-run.json) says the agent opened `robot-task-verification` first, without a prompt naming BIRCH. The operator had installed the skills with `npx skills add`. Plugin loading was checked separately.

The agent identified an approximately 6 mm offset in the camera-to-base transform and tested a correction. The controller reported success every time. An independent seating gauge measured **0/32 before and 32/32 after**. Repeated cycles at identical starts count once. A separate recheck on 32 different starts gave the same counts. This is one agent session. A matched run without BIRCH is missing. It cannot establish a benefit from the skill or identify a physical cause.

### Claude Code plugin update

We installed `birch@exokern` 1.5.0 in two clean local scopes using Claude Code 2.1.354 and a local Git mirror. We refreshed the marketplace and ran `claude plugin update birch@exokern --scope local` in each. Both catalogs served the same 1.6.0 files except for the version in the plugin manifest.

| Manifest version | CLI outcome | Installed files after the command |
| --- | --- | --- |
| 1.6.0 | `updated` | All 86 matched 1.6.0 |
| 1.5.0 kept as a control | `up_to_date` | All 86 still matched 1.5.0 |

The [update record](evidence/claude-plugin-update.json) identifies the two installed trees. The [release test](../tests/test_skill.py) compares the plugin version with the Python package version. This check covers an explicit local update. Automatic updates and model behavior were outside the test.

### Fetch demonstration and reset sensitivity

A separate Codex session recorded 98 demonstrations for `FetchPickAndPlace-v4` and exported a 5,885-byte ONNX policy. A time-only baseline scored 0/30 during development. The exported model ran in a separate process with NumPy and ONNX Runtime, without training packages. On the [50 reserved starts](evidence/fetch-01-plan.json), success required the simulated object to finish **less than 50 mm** from the target at step 50. Every object started outside that distance. The gripper could still be holding the object.

| Initial condition and raw measurements | Policy | Zero actions | Median final error, policy |
| --- | ---: | ---: | ---: |
| [Original simulator reset](evidence/fetch-01.json) | 50/50 | 0/50 | 2.054 mm |
| [Raised torso and hand target](evidence/fetch-01-lift.json) | 0/50 | 0/50 | 243.147 mm |

**The original reset put the torso lift 37.33 mm below its model limit.** Raising the lift and its motion-capture target by 38.33 mm started the lift 1 mm inside the limit. The model, seeds, object positions and goals stayed the same. The result did not transfer to this change in initial state. Some joints also exceeded their limits during the second trial. Neither result establishes a feasible physical trajectory.

The [evidence test](../tests/test_fetch_evidence.py) recomputes the counts and errors from those files. A fresh replay of both conditions reproduced both measurement files byte for byte on the original host with Gymnasium Robotics 1.4.3, MuJoCo 4.2.0 and ONNX Runtime 1.32.0. The files contain per-start measurements. Weights and trajectories are outside this evidence set.

### Published project starter

We used the [1.2.0 project ZIP](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-project-1.2.0.zip) for the installation group. Each fresh Codex process received a single prompt, the same prepared CPU libraries and 30 minutes. No further user answers were supplied. The ZIP contains project instructions and the skill. All six sessions with the ZIP opened the skill. The [individual measurements](evidence/fetch-starter.json) include the prompt, policy digests, training start checks and all 1,800 final distances and peak lifts. The [evidence test](../tests/test_fetch_evidence.py) recomputes the decisions.

| FetchPickAndPlace-v4 | 6.3 without | 6.3 with | 6.2 without | 6.2 with |
| --- | ---: | ---: | ---: | ---: |
| Projects passing the original task | 3/3 | 3/3 | 3/3 | 3/3 |
| Passing at all three reset heights | 2/3 | 3/3 | 2/3 | 3/3 |
| Training starts within torso limits, by session (post hoc) | 0/3 | 3/3 | 0/3 | 3/3 |
| Median time | 163.54 s | 161.20 s | 82.37 s | 103.33 s |
| Mean time | 158.78 s | 162.02 s | 78.95 s | 102.02 s |

Each submission ran its exported ONNX policy without training packages. A separate adapter used the submission's input and output conventions. The original test required success on at least 40 of 50 held-out starts and at least 70% of the 24 higher goals. The object had to rise by any positive amount and finish less than 50 mm from the target after 50 actions. We measured position independently and checked simulator agreement. No held-out starts were already solved. The zero-action control succeeded 0/50 times at every height. The task does not require release.

We also set the initial torso height to 39.6 and 72.6 mm, moving the hand reference by the same amount. We knew the reset issue from development and specified these tests before the comparison. One control per model passed the original task and missed the threshold at 72.6 mm. For 6.3 the count fell from 50/50 to 0/50. For 6.2 it fell from 48/50 to 17/50. We replayed all twelve submissions from the saved files.

**Training starts, checked after scoring.** All six control sessions used the default torso position of 1.27 mm, 37.33 mm below its model minimum. All six starter sessions adjusted it to between 49.99 and 79.99 mm. We reconstructed the observations at 2,039 retained training starts with a maximum absolute difference below 0.00000006. The torso limits in the simulator were 38.6 to 386.1 mm. Another training difference was the number of cubes already within 50 mm of the goal at reset. This occurred in 39 of 1,330 retained demonstrations without the starter and 0 of 709 with it.

In one 6.2 session a finger fell 0.0002 mm outside its range after settling. This failed an exact bound check while falling within the submitted tolerance of 0.01 mm.

The CLI used `gpt-6.3-astra`, then `gpt-6.2-astra`, both at medium effort. This comparison measures the whole starter package. The independent units are the three sessions per group. The same scenes recur across heights. Background work and service latency vary. Four of the six controls passed at every height despite the out-of-range starts. We cannot isolate the effect of adjusting the torso or establish a general speed advantage. These results give no clear reason to prefer one model.

### Did the cube leave the table?

**All 50 original successes included a supported lift.** We replayed the saved exports and checked the lowest corner of the rotated cube, table contact and normal forces at both fingers every 2 ms. The [contact records](evidence/fetch-contact.json) show when each condition held. We required 20 consecutive samples clear of the table with positive force at both fingers.

Two of the 17 hits at 72.6 mm in the last 6.2 control session missed that additional check. One cube rose 0.605 mm at its centre while touching the table throughout. The other cleared it in the grasp for eight consecutive samples. The original scores stand. This follow-up changes no session-level pass decision.

### Did the motion stay within the model limits?

We adapted a fitting method from a session without the starter. All 242 demonstrations began inside the joint limits but exceeded a finger limit during motion. We recorded them again with a different starting arm posture and bounded gripper and descent commands, then trained on the applied actions. Eight other starts already met the goal and were excluded.

We used 100 new unsolved starts at four torso heights each. All five variants shared the revised posture. The task required a supported lift and a final error under 50 mm. The motion check also required all nine joint limits and only the expected contacts at every sampled step.

| Export on the same 400 trials | Task passed | Task and motion passed |
| --- | ---: | ---: |
| Original 50-start model | 0 | 0 |
| Fit before re-recording | 400 | 0 |
| Fit after re-recording | 400 | 400 |
| Same fit with explicit command bounds | 400 | 400 |
| Zero actions | 0 | 0 |

The earlier fit exceeded a joint limit in every trial. Its fingers touched the table in 84. Adding command bounds to the new fit gave no further success gain. This [simulation follow-up](evidence/fetch-motion.json) tested carrying the cube. It did not test release, physical operation or an agent advantage. [Recompute both tables and the contact check](../tests/test_fetch_evidence.py).

**Sampling changed the diagnosis.** We reran all 2,000 trials with the [portable observer](../skills/birch-robotics-engineer/scripts/motion.py). The peak excess per joint matched the earlier independent calculation in every trial. For the fit before re-recording, the final sample alone missed excursions in all 400 trials. Sampling after every command (40 ms) detected them in all 400, but the largest observed finger excess was only 1.722 mm. Sampling every integration step (2 ms) showed 6.853 mm. [Per-trial comparison](evidence/fetch-sampling.json) · [Use with MuJoCo](../skills/birch-robotics-engineer/references/evaluation.md#check-modeled-joint-positions)

### Separating robot and fixture motion

The [motion tests](../tests/test_joint_trace.py) place an arm, a finger, a free object and a separate door in the same MuJoCo scene. The door begins outside its range. The scene keeps that result while the arm and its finger stay within their declared ranges. A separate check leaves a joint without a range and a bounded ball joint unverified.

For a fixed trial, a shorter count cannot replace the plan. For an event-terminated trial, the caller supplies an independent count of executed integration steps. Missing or repeated samples, a stale final observation or a missing count leave coverage incomplete. An observed violation remains visible even with incomplete coverage. These checks describe sampled positions. They provide no evidence about hardware or safe forces.

### Rebuilding the Fetch project on two systems

[Run the CPU example](../examples/fetch/README.md) · [Individual measurements and export hashes](evidence/fetch-rebuild.json) · [Recompute the scores](../tests/test_fetch_example.py)

We rebuilt the fit after re-recording, without the additional command bounds. Each system generated 242 training demonstrations and excluded the same eight solved starts. Each exported model ran on both systems in a separate inference process without the simulator or training packages. Ubuntu ran in an ARM64 guest on the same Mac.

| Trained on | Evaluated on macOS | Evaluated on Ubuntu |
| --- | ---: | ---: |
| macOS | 400/400 | 400/400 |
| Ubuntu | 400/400 | 400/400 |

Each cell reuses the same 100 starts at four heights. The check also required a fresh measurement of the integrated cube position at two seconds. The largest such error was 5.753 mm rounded up. No idle control reached the goal. Replaying the commands with the original simulator stepping function reproduced the observations.

The recordings and models had different hashes across systems. Switching exports on the same system changed the final error by less than 0.0065 mm in every trial. Repeating the build on each system reproduced its own recordings, model and measurements byte for byte. This tests reproducibility on a known task. It adds no agent sessions or physical trials.

### Independent task verifiers in Docker

[Upstream RLE-Bench revision](https://github.com/RLE-Bench/RLE-Bench/tree/c6bf572283b5453c0ee76eaa3054f23d691e433d) · [Individual scores, task digests and times](evidence/rle-bench.json)

Two separate comparisons used the original CPU tasks and Docker verifiers under Harbor on Linux ARM64. A custom local transport connected Codex with `gpt-6.3-astra` at medium effort to each isolated environment. The treatment installed only the robotics skill. Each series had its own fresh controls, with the order within each pair reversed in the second series. The task prompts and verifiers were unchanged. No task solutions are included here. The results are local measurements outside the official leaderboard.

The two score columns are arithmetic means of three trials per condition. Higher is better. Differences use unrounded scores. W/T/L counts pairs by repetition index. Path counts sessions that named the exact entry path in a tool call. Returned counts sessions where the complete installed `SKILL.md` appeared in a tool result, checked after scoring. A wildcard can deliver the text without naming the path. Receiving it does not demonstrate that the agent applied it. All assigned runs count.

| Skill | Task | Without | With | Difference | W/T/L | Path | Returned |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier | 07 | 0.86120 | 0.86117 | -0.00003 | 2/0/1 | 3/3 | 3/3 |
| Earlier | 08 | 0.60997 | 0.58657 | -0.02340 | 0/0/3 | 3/3 | 3/3 |
| Earlier | 09 | 0.65710 | 0.65307 | -0.00403 | 0/0/3 | 3/3 | 3/3 |
| 1.2.0 | 07 | 0.92463 | 0.91443 | -0.01020 | 1/0/2 | 3/3 | 3/3 |
| 1.2.0 | 08 | 0.58727 | 0.59717 | +0.00990 | 3/0/0 | 1/3 | 3/3 |
| 1.2.0 | 09 | 0.64578 | 0.59748 | -0.04830 | 1/0/2 | 3/3 | 3/3 |

**The comparison did not establish an overall gain.** Version 1.2.0 led in five of nine pairs and had the higher mean on task 08 only. Equally weighting the three task means gives 0.7030 with the skill and 0.7192 without it. The earlier version led in two pairs. On task 08, the third pair accounted for 0.0286 of the 0.0297 total point difference across the three pairs. On task 09, the largest mean drop was on the UR5e profile (0.1108). The robot profiles are simulated.

An initial environment setup failed before a working Docker connection. A diagnostic attempt with no approved tool connection scored zero without accessing the task. Both precede the matched runs and are excluded. Agent times include tool and model waits and exclude independent grading. The second task 07 trial with 1.2.0 logged seven capacity errors before completion. Its 3,201.086 seconds remain in the data. The host reclaimed inactive build cache near the end of the third task 08 control in that series. The Docker image IDs were unchanged. These timings cannot isolate the cost of using a skill. Neither the benchmarks nor the small sample establish performance on a physical robot.

### Earlier checks

A small pre-release blind exercise compared the same underlying model, prompt, tools and inputs with and without the skill. Each run had a six-minute or 14-shell-call ceiling. A separate reviewer scored anonymized answers using a [12-point rubric](../evaluations/rubric.md). Without the skill the result was 11/12 using seven calls. With it the result was 12/12 using ten calls. The difference was explicit recognition that actual gripper feedback was missing. Neither answer specified the action forecast horizon. Subsequent guidance and dataset checks address this. One paired exercise cannot establish average benefit. Use [the fixture generator](../evaluations/prepare.py) and fresh cases for replication.

The [brand swap test](../tests/test_selection.py) covers reuse, a narrow adapter and no passing option. It verifies the deterministic comparison code. Agent behavior under an unbiased supplier search needs separate review.

## Engineering skill checks

- **Selection.** The [setup tests](../tests/test_setup.py) cover no-lab experiments, multiple candidates, requested overrides, saved choices, cloud approval boundaries and Isaac Lab version conflicts. Local probes created a LeRobot observation with a read-only feature array and tested MuJoCo 3.17.0 and [Newton](https://github.com/newton-physics/newton) 1.9.0 with Warp 1.20.1. The free-fall test measured a drop after 100 ms under 9.81 m/s². Both engines gave about 49.540 mm at 1 ms per step and 49.295 mm at 0.5 ms. The analytical value was 49.050 mm. See [the CPU checks](evidence/transfer.json). Isaac Sim, Isaac Lab, GPU physics and physical integration remain untested.
- **Natural language.** A recipient of the German request identified two possible objects in the same source, asked for clarification and did not invent a destination. The scripted checker takes structured roles from the agent. In a separate fixed [pick fixture](../skills/birch-robotics-engineer/references/requests.md), MuJoCo measured a 145.6 mm lift and 0.25 s hold. Leaving the jaws open failed. The episode stopped at the lift. Spoken input, live perception and physical execution were outside this test.
- **Camera replacement.** [Required slots](../skills/robot-check/assets/requirements.json), matching and shifted captures and [counterexamples](../tests/test_robot_check.py) distinguish a working remap, loss of one input and a camera in the wrong slot. A per-episode audit in `birch infer` checks receipt at the software boundary. It cannot validate sensor calibration.
- **Task outcomes.** The [dock and placement fixtures](../skills/robot-task-verification/assets) each have two confirmed passes, one failure, two unknowns and a conflict. One false positive and one false negative per fixture. In the docking failure both meters fall to 0 W inside a required 7.5 W interval. [Tests](../tests/test_verify_task.py) cover missing evidence and shared sources.
- **Hub and compute.** Public model and dataset metadata and a six-file download preview were inspected with Hugging Face CLI. A dry run of HF Jobs parsed a five-minute configuration with no submission. In the isolated access check RunPod and HF needed credentials. The Brev CLI was missing. This says nothing about an account elsewhere, GPU availability, quotas or prices. No hosted computation, uploads or billing.
- **Distribution.** GitHub CLI 2.92.0 selected the project locations for Codex, Claude Code, Antigravity and GitHub Copilot in temporary repositories. The setup script ran in each. This verifies installation layout, leaving the behavior of the individual chat hosts open. Across the skill and task indexes, 32 external entry files were checked at their pinned revisions, including [Hugging Face Papers](https://github.com/huggingface/skills/blob/a36995947892afcd42e27f168c9d9962f54ff273/skills/huggingface-papers/SKILL.md). The Git blob IDs matched. Staging selected Google DeepMind, Hugging Face, Robium and NVIDIA skills produced review folders. No third-party skill was activated in a personal agent.

## Installation and environments

Core software was exercised on macOS with Python 3.11 through 3.14. Optional dependencies were tested in specific environments. Use Python 3.13 for the documented learning examples. A distribution being present is weaker evidence than a functional check. Run `birch doctor` and review the versions and warnings.

- Keep capture and simulation in separate environments. Use the source checkout and `uv sync --locked` as shown above for PushT. Gym PushT 0.1.8 and LeRobot 0.7.1 request overlapping distributions. The [project settings](../pyproject.toml) retain one provider each, `pygame-ce` and `opencv-python-headless`. See [LeRobot's pygame exclusion](https://github.com/huggingface/lerobot/blob/main/pyproject.toml) and [OpenCV packaging guidance](https://pypi.org/project/opencv-python-headless/).
- Standard package checkers still report Gym PushT's two distribution names, `pygame` and `opencv-python`, as missing. Check `birch doctor` and verify an actual simulator run. Installing the duplicate packages can overwrite their shared modules. A wheel installer alone does not apply the project's uv exclusions. On macOS the learning extras pin the tested headless OpenCV 4.11.0.86. The 4.13 and 4.14 wheels produced duplicate AVFAudio and SDL class warnings when loaded with PyAV and pygame-ce. Keep these optional environments off acquisition machines.
- Recorded simulation versions include gym-pusht 0.1.8, pymunk 6.11.1, LeRobot 0.7.1, Torch 2.15.0, Diffusers 0.39.0, MuJoCo 3.17.0 and NumPy 2.5.5. The comparison was executed offline after fetching the pinned weights. Use fresh outputs and retain the installed package list per run.
- The optional camera adapter read a local generated video. Compatibility with any physical camera or controller, other operating systems, GPU training, remote billing, production response times and physical deployment remain unverified.

[Test instructions](../CONTRIBUTING.md) · [Security](../SECURITY.md) · [Home](../README.md)
