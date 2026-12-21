# Starting points for a current comparison

This is a discovery index. It confers no access, warranty or ranking. Verify the current release, what is installed, maintained branch, supported platform, usage rights and cost on the day of a decision. Prefer versioned primary documentation and a small reproducible test. Search beyond this list.

| Need | Primary sources to consider |
| --- | --- |
| Hardware and drivers | Matched manufacturer manual and SDK, [ROS Index](https://index.ros.org/), [ROS 2 driver directory](https://github.com/Exokern/awesome-ros2-robot-drivers), [ROS message definitions](https://github.com/ros2/common_interfaces) |
| Planning and dynamics | [ROS 2](https://docs.ros.org/), [MoveIt 2](https://moveit.picknik.ai/main/index.html), [Pinocchio](https://github.com/stack-of-tasks/pinocchio), [cuRobo](https://github.com/NVlabs/curobo), vendor tools |
| Simulation | [MuJoCo](https://mujoco.readthedocs.io/en/stable/), [Gazebo](https://gazebosim.org/docs/latest/ros_installation/), [Isaac Sim](https://docs.isaacsim.omniverse.nvidia.com/), [Genesis](https://github.com/Genesis-Embodied-AI/genesis-world) |
| Robot learning | [LeRobot](https://github.com/huggingface/lerobot), [Isaac Lab](https://github.com/isaac-sim/IsaacLab), [robomimic](https://github.com/ARISE-Initiative/robomimic) |
| Generalist policies | [GR00T](https://github.com/NVIDIA/Isaac-GR00T), [OpenPI](https://github.com/Physical-Intelligence/openpi), [SmolVLA](https://huggingface.co/docs/lerobot/smolvla) |
| Data and models | [Hugging Face](https://huggingface.co/), [LeRobot v3](https://huggingface.co/docs/lerobot/lerobot-dataset-v3), [Open X-Embodiment](https://github.com/google-deepmind/open_x_embodiment) |
| Capture and inspection | [rosbag2](https://github.com/ros2/rosbag2), [rosbags](https://ternaris.gitlab.io/rosbags/topics/highlevel.html), [MCAP](https://mcap.dev/), [Rerun](https://rerun.io/docs), [Foxglove](https://docs.foxglove.dev/), [LeRobot tools](https://huggingface.co/docs/lerobot/using_dataset_tools) |
| Compute | Existing local host or approved cluster, [RunPod](https://docs.runpod.io/), [Modal](https://modal.com/docs), [Lambda](https://docs.lambda.com/) |
| Evaluation | Existing acceptance rig, [Gym PushT](https://github.com/huggingface/gym-pusht), [XPolicyLab](https://github.com/XPolicyLab/XPolicyLab), [Inspect Robots](https://github.com/robocurve/inspect-robots) |
| Diagnosis | Manufacturer logs, [RoboDiag](https://github.com/YueBit/robodiag-harness), [ros2-snapshot](https://pypi.org/project/ros2-snapshot/), [Known Robot](https://knownrobot.com/validator) |
| Other engineering agents | [Robium](https://github.com/robium-ai/robium), [Google DeepMind](https://github.com/google-deepmind/robotics-antigravity-plugin), [NVIDIA](https://github.com/NVIDIA/skills), [RoboDK](https://github.com/RoboDK/RoboDK-Agent-Skills) |
| Runtime and handoff | Native runtime, [ONNX Runtime](https://onnxruntime.ai/docs/), [TensorRT](https://docs.nvidia.com/deeplearning/tensorrt/latest/), native manifests and [Robot Skill Spec](https://github.com/Exokern/robot-skill-spec) |

## Review a candidate

Prefer upstream data over marketing text. Check what an integration can read, what it can write, how it behaves on startup and disconnect, where it sends data, dependencies, update and rollback process, license compatibility and maintainers. An entry in an index or a recent commit cannot establish compatibility. Do not install a second agent, grant privileges or send project files to an online validator without approval.

For a concrete example, inspect the [FAIRINO Python SDK releases](https://github.com/FAIR-INNOVATION/fairino-python-sdk/releases) against the installed controller. The [FR5 VR teleoperation project](https://github.com/XHAKA3456/fr5_vr_teleop) is a research lead for an arm plus Quest, not a passive recorder by default. Check rights, actual control calls and controller compatibility before any reuse. Also inspect [LeRobot's recording entry point](https://github.com/huggingface/lerobot/blob/main/src/lerobot/scripts/lerobot_record.py) before treating it as read-only. Never run an unfamiliar controller example against a real system to discover what it does.
