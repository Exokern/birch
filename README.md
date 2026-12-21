# BIRCH

**AI Robotics Engineer**

Describe what you want a robot to do. BIRCH helps your AI agent identify the equipment, write software, record demonstrations and diagnose failures. Start with an idea, photos, a repository or a recording.

[Deutsch](docs/de.md) · [22-second recorder demo](https://github.com/Exokern/birch/releases/download/v1.1.1/birch-recorder.mp4) · [Evidence and limitations](docs/validation.md) · [Release files](https://github.com/Exokern/birch/releases/tag/v1.1.1)

## Install the skill

Use a host that supports [Agent Skills](https://agentskills.io/). In your project, with a recent [GitHub CLI](https://cli.github.com/manual/gh_skill_install), run

```sh
gh skill install Exokern/birch birch@v1.1.1 --agent github-copilot --scope project
```

Choose your host with `--agent` or use the [portable ZIP](https://github.com/Exokern/birch/releases/download/v1.1.1/birch-skill-1.1.1.zip). Extract the `birch` folder into the host's skill directory and review [SKILL.md](skills/birch/SKILL.md). Restart the host if needed. The host provides the model, file access and permissions. The skill includes portable Python 3.11+ tools and guides loaded as needed. For Claude Code, Codex or Antigravity use `--agent claude-code`, `--agent codex` or `--agent antigravity` in the same command. The optional companion supplies recording, simulation and model execution.

Try one of these requests in your language.

> BIRCH, I unpacked my first robot. Help me identify the controller and plan the first checks. I have the packing list and photos.

> My wrist camera changed. Check the recording, topic names and remaps. Show which input actually broke.

> Before I collect demonstrations, check the clocks, camera exposures, gripper feedback and action labels. Tell me which evidence is missing.

## Let BIRCH choose, or choose yourself

Start with your goal. BIRCH checks the existing project and recommends a next step. You can keep your tools or choose simulation, learning and compute independently. A local MuJoCo experiment can coexist with LeRobot. A project using Isaac Sim, Isaac Lab, Gazebo or another environment can keep it. Recording or training from existing data may need no simulator.

| Ask in chat | What to expect |
| --- | --- |
| “Pick X from Y.” | Check the named object, source, current scene and ambiguity. [Preview or simulate](skills/birch/references/requests.md) without moving equipment. Dictation depends on the host |
| “Teach this task from my demonstrations.” | Inspect timestamps and action labels, keep original sessions together and compare existing methods with a [local training run](docs/learning.md) |
| “I have a model on Hugging Face. Will it run on my edge computer?” | Inspect the exact artifact and perform [offline comparison on held-out inputs](docs/edge.md) for compatible checkpoints |
| “Can I train on RunPod, NVIDIA Brev or Hugging Face Jobs?” | Check [access, budget and recovery](skills/birch/references/compute.md). No job is submitted by the included tools |

With the companion installed, try `birch setup --guided` or ask your agent to run `birch setup --goal train --workspace PROJECT`. [How the choice works](docs/decisions.md)

## Use a specialist on its own

Install any row by replacing `birch@v1.1.1` in the command above with the indicated skill and version. The BIRCH entry point can also use the same checks through the companion.

| GitHub skill | Question |
| --- | --- |
| [robot-check@v1.1.1](skills/robot-check) | Which functions lost a required input after this change? |
| [robot-task-verification@v1.1.1](skills/robot-task-verification) | Did a separate measurement confirm success? |
| [robot-policy-deployment@v1.1.1](skills/robot-policy-deployment) | Does the converted policy preserve actions and meet the timing budget? |

Find existing [engineering skills](skills/birch/references/skills.md) and browse the [task store](store/) for specific examples such as insertion, docking and transfer. Each entry has its own evidence and limits.

## Try the recorder without a robot

The optional companion runs on the computer that holds the data. This command uses [uv](https://docs.astral.sh/uv/guides/tools/) and Git to open a local simulation. The first run downloads the package and its dependencies.

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.1.1 birch demo
```

Select **Start recording** and wait 9.5 seconds. Save the transfer, scrub the cameras and joints in **Episodes**, then inspect **Coverage**. A repeated replay counts once. Edit the project name and optional local logo in the upper left. Stop the local server with Ctrl+C.

![The local recorder showing two simulated cameras, state traces, the gripper and measured input rates](docs/recorder.png)

## Teach and test a transfer

Use a fresh workspace with Git and uv. The commands below use POSIX paths. The [setup guide](skills/birch/references/setup.md) lists optional dependencies.

```sh
git clone --branch v1.1.1 --depth 1 https://github.com/Exokern/birch.git
cd birch
uv venv --python 3.13 .venv
uv pip install --python .venv ".[simulation]"
. .venv/bin/activate
birch doctor
birch practice ../transfer
birch practice ../transfer --verify
```

Open `../transfer/REPORT.md`. The simulated arm demonstrates 20 transfers. Two attempts reach the target with the part misplaced. A separate measurement of the part rejects them. BIRCH fits a trajectory model on the remaining 18 and checks eight new starts against nearest replay and a geometric procedure. In the recorded run, the geometric procedure matched the fitted model. The recommended choice was to keep it. [Reproduce the result and a failure caused by a 6 mm pose error](docs/learning.md).

## Work on your system

| Starting point | What BIRCH can do with the right access |
| --- | --- |
| A first arm, mobile base or custom mechanism | [Identify the kit and controller](skills/birch/references/onboarding.md), track open checks and keep a [local project record](skills/birch/references/evidence.md) |
| A design, new part or hardware change | [Check reach, calibration, mirrored variants, ROS inputs and timing](docs/engineering.md) |
| A ready observation interface | [Check clocks before capture](skills/birch/references/timing.md), record a pilot, review MCAP, diagnose missing signals and measure storage needs |
| Existing files or running software | [Read ROS 2 bags, selected topics or a JSON Lines stream](docs/recording.md) |
| Training data | [Inspect images and actions, keep original demonstrations together and train locally](docs/learning.md) |
| A policy or existing controller | [Compare alternatives on matched trials](docs/validation.md) and prepare a [deployment review](skills/birch/references/deployment.md) |

BIRCH is vendor-neutral. It considers the existing solution alongside commercial, open and custom alternatives. Verify the actual device, driver and version. The [source index](skills/birch/references/sources.md) is a starting point, and [selection guidance](skills/birch/references/selection.md) explains when a small adapter or a new component is justified.

**Operating boundary.** The companion reads observations. It provides no physical robot command, commissioning, safety change or hardware deployment endpoint. A professional responsible for the installation must assess those steps on site. Hardware compatibility and physical performance remain unverified. Local files may contain sensitive images and identifiers. Check what your AI host transmits before granting access. See [security and data handling](SECURITY.md).

[Contribute](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · [Notices](NOTICE)

<sub>Published by EXOKERN</sub>
