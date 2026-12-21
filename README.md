# BIRCH

**AI Robotics Engineer**

Describe what you want a robot to do. BIRCH helps your AI agent identify the equipment, write software, record demonstrations and diagnose failures. Start with an idea, photos, a repository or a recording.

[Deutsch](docs/de.md) · [22-second recorder demo](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-recorder.mp4) · [Evidence and limitations](docs/validation.md) · [Release files](https://github.com/Exokern/birch/releases/tag/v1.2.0)

## Install the skill

**New project.** [Download the project ZIP](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-project-1.2.0.zip), unpack it into a new directory and open `birch-project` in Codex or Claude Code. It contains the skill and a short [Codex](https://developers.openai.com/codex/guides/agents-md/) or [Claude Code](https://code.claude.com/docs/en/memory) project instruction to use it for robotics. Keep existing project instructions intact.

**Existing project.** Use a current [GitHub CLI](https://cli.github.com/manual/gh_skill_install) from your repository. Choose one command for your agent.

```sh
# Codex
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent codex --scope project

# Claude Code
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent claude-code --scope project
```

For other [Agent Skills](https://agentskills.io/) hosts, use the corresponding `--agent` value or extract the `birch-robotics-engineer` folder from the [portable ZIP](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-robotics-engineer-skill-1.2.0.zip) into your host's skill directory. Review [SKILL.md](skills/birch-robotics-engineer/SKILL.md) and start a fresh session. The host supplies the model, permissions and local tools. The scripts use Python 3.11+. Recording and model execution can use the [optional companion](skills/birch-robotics-engineer/references/setup.md).

If an older `birch` skill is installed, keep any local edits and disable that copy before starting a new session. The command-line companion is still called `birch`.

## Try a complete project without hardware

> Teach the simulated arm in FetchPickAndPlace-v4 to lift a block and reach its target from demonstrations you record on this laptop. Fix any failures and verify the exported ONNX model on new starts without the training packages.

In a fresh Codex session, the agent used 98 demonstrations and set aside two starts already at the goal. It trained a policy and exported a 5,885-byte model. On 50 additional simulation starts the object reached the target in all 50. A controller that always returned zero reached 0 of 50. The check measures object position and does not require releasing the object. The task also worked without the skill. See [the comparisons and their limits](docs/validation.md#assistant-behavior).

## Start where you are

> BIRCH, I unpacked my first robot. Help me identify the controller and plan the first checks. I have the packing list and photos.

> My wrist camera changed. Check the recording, topic names and remaps. Show which input actually broke.

> Before I collect demonstrations, check the clocks, camera exposures, gripper feedback and action labels. Tell me which evidence is missing.

## Let BIRCH choose, or choose yourself

Start with your goal. BIRCH checks the existing project and recommends a next step. You can keep your tools or choose simulation, learning and compute independently. A local MuJoCo experiment can coexist with LeRobot. A project using Isaac Sim, Isaac Lab, Gazebo or another environment can keep it. Recording or training from existing data may need no simulator.

| Ask in chat | What to expect |
| --- | --- |
| “Pick X from Y.” | Check the named object, source, current scene and ambiguity. [Preview or simulate](skills/birch-robotics-engineer/references/requests.md) without moving equipment. Dictation depends on the host |
| “Teach this task from my demonstrations.” | Inspect timestamps and action labels, keep original sessions together and compare existing methods with a [local training run](docs/learning.md) |
| “I have a model on Hugging Face. Will it run on my edge computer?” | Inspect the exact artifact and perform [offline comparison on held-out inputs](docs/edge.md) for compatible checkpoints |
| “Can I train on RunPod, NVIDIA Brev or Hugging Face Jobs?” | Check [access, budget and recovery](skills/birch-robotics-engineer/references/compute.md). No job is submitted by the included tools |

With the companion installed, try `birch setup --guided` or ask your agent to run `birch setup --goal train --workspace PROJECT`. [How the choice works](docs/decisions.md)

## Use a specialist on its own

Install any row by replacing `birch-robotics-engineer@v1.2.0` in the command above with the indicated skill and version. The BIRCH entry point can also use the same checks through the companion.

| GitHub skill | Question |
| --- | --- |
| [robot-check@v1.2.0](skills/robot-check) | Which functions lost a required input after this change? |
| [robot-task-verification@v1.2.0](skills/robot-task-verification) | Did a separate measurement confirm success? |
| [robot-policy-deployment@v1.2.0](skills/robot-policy-deployment) | Does the converted policy preserve actions and meet the timing budget? |

Find existing [engineering skills](skills/birch-robotics-engineer/references/skills.md) and browse the [task store](store/) for specific examples such as insertion, docking and transfer. Each entry has its own evidence and limits.

## Try the recorder without a robot

The optional companion runs on the computer that holds the data. This command uses [uv](https://docs.astral.sh/uv/guides/tools/) and Git to open a local simulation. The first run downloads the package and its dependencies.

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.2.0 birch demo
```

Select **Start recording** and wait 9.5 seconds. Save the transfer, scrub the cameras and joints in **Episodes**, then inspect **Coverage**. A repeated replay counts once. Edit the project name and optional local logo in the upper left. Stop the local server with Ctrl+C.

![The local recorder showing two simulated cameras, state traces, the gripper and measured input rates](docs/recorder.png)

## Teach and test a transfer

Use a fresh workspace with Git and uv. The commands below use POSIX paths. The [setup guide](skills/birch-robotics-engineer/references/setup.md) lists optional dependencies.

```sh
git clone --branch v1.2.0 --depth 1 https://github.com/Exokern/birch.git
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
| A first arm, mobile base or custom mechanism | [Identify the kit and controller](skills/birch-robotics-engineer/references/onboarding.md), track open checks and keep a [local project record](skills/birch-robotics-engineer/references/evidence.md) |
| A design, new part or hardware change | [Check reach, calibration, mirrored variants, ROS inputs and timing](docs/engineering.md) |
| A ready observation interface | [Check clocks before capture](skills/birch-robotics-engineer/references/timing.md), record a pilot, review MCAP, diagnose missing signals and measure storage needs |
| Existing files or running software | [Read ROS 2 bags, selected topics or a JSON Lines stream](docs/recording.md) |
| Training data | [Inspect images and actions, keep original demonstrations together and train locally](docs/learning.md) |
| A policy or existing controller | [Compare alternatives on matched trials](docs/validation.md) and prepare a [deployment review](skills/birch-robotics-engineer/references/deployment.md) |

BIRCH is vendor-neutral. It considers the existing solution alongside commercial, open and custom alternatives. Verify the actual device, driver and version. The [source index](skills/birch-robotics-engineer/references/sources.md) is a starting point, and [selection guidance](skills/birch-robotics-engineer/references/selection.md) explains when a small adapter or a new component is justified.

**Operating boundary.** The companion reads observations. It provides no physical robot command, commissioning, safety change or hardware deployment endpoint. A professional responsible for the installation must assess those steps on site. Hardware compatibility and physical performance remain unverified. Local files may contain sensitive images and identifiers. Check what your AI host transmits before granting access. See [security and data handling](SECURITY.md).

[Contribute](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · [Notices](NOTICE)

<sub>Published by EXOKERN</sub>
