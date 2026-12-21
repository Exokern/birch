# How BIRCH chooses tools

The starting point is the user's task, the present system and a test that could disprove success. The user can keep an existing stack, accept a recommendation, change one component or skip setup. A new operator can start by describing what they want. A specialist can name an exact stack and benchmark. See [the setup guide](../skills/birch-robotics-engineer/references/setup.md).

## Lessons from existing tools

[Google DeepMind's Antigravity overview](https://github.com/google-deepmind/robotics-antigravity-plugin/blob/d4a1de712f7be21e3838fe1a67ae9b92c97361bb/plugins/robotics_overview/skills/robotics-overview/SKILL.md) routes questions across specialized plugins, including MuJoCo simulation, and points to CAD when the work calls for it. [Robium's simulation guide](https://github.com/robium-ai/robium/blob/ce944953d11ccdbd32613c4746389bc78a24e8c5/skills/simulation/SKILL.md) starts with suitable existing examples and asks which constraint matters most. We adopted those design ideas. BIRCH keeps one portable entry and brings in a specialist when a concrete check calls for it.

1. Inspect project history, the authorized source directory, relevant package manifests and the available machine. For a broken camera or an unknown controller, begin with its evidence. A simulator install can wait.
2. Separate the decisions. A local contact test might use [MuJoCo](https://mujoco.readthedocs.io/en/stable/overview.html). For a ROS mobile robot investigate [Gazebo](https://gazebosim.org/docs/latest/ros2_overview/). For rendered sensors consider [Isaac Sim](https://docs.isaacsim.omniverse.nvidia.com/latest/installation/requirements.html). For many parallel training environments verify [Isaac Lab and its supported backends](https://isaac-sim.github.io/IsaacLab/main/source/setup/installation/binaries_installation.html). An existing project may dictate a different choice.
3. For demonstration data or a trained checkpoint, [LeRobot](https://huggingface.co/docs/lerobot/simulation) can be useful with or without an external simulator. Verify the mapping with a real observation, reset and single step. Choose where to compute separately. Cloud preference never implies an account, authorization or available budget.
4. Give one recommendation, its rationale, an alternative and the observation that would change the choice. Retain explicit preferences in the project. Ask about conflicts. Treat the inventory as a starting point, confirm access with a small operation and retain its results.

Try `birch setup --goal train`, `birch setup --goal simulate --focus navigation`, or `birch setup --goal train --sim mujoco --learning lerobot --probe` in a reviewed environment. The last command tests separate software operations. It leaves the project-specific connection open. Use `birch setup --guided --lang de` for a terminal conversation. The host can do the same work without making the user operate a command line.

## Scope of the three engineering skills

The review used three focused searches, primary source inspection and counterexamples. These are scoped build decisions. We have no evidence that every commercial tool, integration or project elsewhere lacks these features. The linked implementations were inspected at the indicated revisions. We separately identify the code exercised in our tests.

### Robot Check

**Keep.** Use the [ROS snapshot diff](https://github.com/fitzyracing1/ros2-snapshot/blob/0cf92bd91dd94908ad7a8e478041a73f5bf05431/src/ros2_snapshot/diff.py), [Known Robot compatibility checks](https://github.com/arcofdescent1/knownrobot/blob/003aaba649f49cecb40fc84b61f861b095d71ba8/robot_skill/compatibility.py) or [TopicForge](https://github.com/yaniswav/TopicForge/blob/da67696f5dc13d2069b6fbba0437b4d8aab9e5dc/docs/TOOLS.md) for the evidence each exposes. The [BIRCH ROS exercise](engineering.md#a-camera-has-changed) checks a resolved route and a real local subscription with simulated publishers. A [LeRobot camera issue](https://github.com/huggingface/lerobot/issues/5118) motivates checking the actual model input.

**Remaining question.** Does a missing or shifted image affect localization, alignment or both? A graph can show publishers while a receiving process drops a frame or fills the wrong input slot. A successful remap should preserve the original capability.

**Small addition.** [Robot Check](../skills/robot-check) joins declared requirements, a time-bounded source record and receipts at each consumer slot. In [three fixtures](../skills/robot-check/assets), a valid remap keeps both functions, losing the wrist feed affects alignment, and shifting the remaining input affects both. The [native ACT replay](edge.md) also writes receipts at the PolicyRunner input. Missing receipts stay unresolved. Use upstream instrumentation in place of this adapter where it already establishes the same evidence.

### Robot Task Verification

**Keep.** [DVIDIA's sensor verifier](https://github.com/Dvidia-Inference/dvidia-training/blob/90e84701ce7d5bc330ef41b02793e2ce037d702d/src/dvidia_training/sensor_goal_verifier.py#L94-L136) already uses sensor evidence. [Inspect Robots](https://github.com/robocurve/inspect-robots/blob/f832625a5cfacb4b8c5b4842c875c34244e03b8b/src/inspect_robots/scorer.py) supports scoring. Reuse their evaluation facilities where they fit. Inspect signal origin carefully. [Nav2's charging dock](https://github.com/ros-navigation/navigation2/blob/098196f87958a6d36c872347c106d870bc5114d1/nav2_docking/opennav_docking/src/simple_charging_dock.cpp#L292-L323) illustrates why a charging indication can depend on how docking was detected.

**Remaining question.** Can a user tell a failed operation, conflicting evidence and missing observations apart? A renamed completion flag has the same origin. Two measurements can disagree. An unsynchronized clock can invalidate a comparison.

**Small addition.** [Robot Task Verification](../skills/robot-task-verification) checks sampled windows, declared lineage, units, coverage and contradictory observations. The [docking fixture](../skills/robot-task-verification/assets/dock-trials.json) includes two independent power samples dropping to zero at the same instant despite a positive report. A separate placement fixture uses different measurements. Each exposes a false positive, a false negative, missing evidence and a conflict. A real installation still needs an independent check of the declared sources and the chosen thresholds. Use an existing task scorer and its evidence export when available.

### Robot Policy Deployment

**Keep.** Use [LeRobot's deployment tools](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/remote_inference/deployment.py) and [PolicyRunner](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/inference/policy_runner.py) for supported models. [NVIDIA's cable insertion workflow](https://github.com/NVIDIA/skills/blob/9ff0dca919ab638204b82ecafdfb011d075d10e5/skills/isaac-cable-insertion-policy-deployment/SKILL.md) belongs with its specific hardware and task. [LeRobot Edge](https://github.com/eddisonpham/LeRobot-Edge/blob/c9e6ae0fc82681b025d018f307877376305e8ccd/lerobot_edge/evaluation/benchmark.py#L210-L277) provides a useful example for benchmarking a different model family.

**Remaining question.** Will a given export preserve every axis and step under a fixed time budget on the actual inputs? A short sample can hide an error later in an action chunk. Reproducing the model can still reproduce a poor policy.

**Small addition.** [Robot Policy Deployment](../skills/robot-policy-deployment) records artifact identities, hashes of original and prepared inputs, the action convention, timing and per-axis error. We used upstream LeRobot, PyTorch and ONNX Runtime. A [recorded comparison](validation.md#training-and-edge-replay) found seven out-of-tolerance predictions after a shorter sample passed. A different candidate passed the replay comparison and failed every task trial. Use an existing validation path if it covers the same checks. Maintain the conversion adapter only for proven combinations.

## Decide when to build

Search beyond the [pinned catalog](../skills/birch-robotics-engineer/assets/catalog.json). An upstream link is a candidate and requires review. An inaccessible option stays untested. Preserve the incumbent and compare the same input, test version, budget and outcome. Record a remaining failure, the smallest remedy, expected benefit, upkeep and the result that would retire it. Try configuration, a narrow adapter or an upstream contribution before proposing a product.

The [brand swap check](../tests/test_selection.py) changes names and order with all technical evidence fixed. It expects reuse, one adapter or an open result in three distinct cases. It tests the comparison code. Independent evaluation of an agent's supplier search remains a separate question.

[Task store](../store) · [Worked training and transfer](edge.md) · [Evidence](validation.md) · [Home](../README.md)
