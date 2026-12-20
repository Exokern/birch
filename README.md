# BIRCH

**AI Robotics Engineer**

Describe what you want a robot to do. BIRCH helps your AI agent identify the equipment, write software, record demonstrations and diagnose failures. Start with an idea, photos, a repository or a recording.

[Deutsch](docs/de.md) · [22-second recorder demo](https://github.com/Exokern/birch/releases/download/v1.0.0/birch-recorder.mp4) · [Evidence and limitations](docs/validation.md) · [Release files](https://github.com/Exokern/birch/releases/tag/v1.0.0)

## Install the skill

Use a host that supports [Agent Skills](https://agentskills.io/). In your project, with a recent [GitHub CLI](https://cli.github.com/manual/gh_skill_install), run

```sh
gh skill install Exokern/birch birch@v1.0.0 --agent github-copilot --scope project
```

Choose your host with `--agent` or use the [portable ZIP](https://github.com/Exokern/birch/releases/download/v1.0.0/birch-skill-1.0.0.zip). Extract the `birch` folder into the host's skill directory and review [SKILL.md](skills/birch/SKILL.md). Restart the host if needed. The host provides the model, file access and permissions. The skill includes two standalone Python 3.11+ scripts and guides it reads as needed.

Try one of these requests in your language.

> BIRCH, I unpacked my first robot. Help me identify the controller and plan the first checks. I have the packing list and photos.

> My wrist camera changed. Check the recording, topic names and remaps. Show which input actually broke.

> Before I collect demonstrations, check the clocks, camera exposures, gripper feedback and action labels. Tell me which evidence is missing.

## Try the recorder without a robot

The optional companion runs on the computer that holds the data. This command uses [uv](https://docs.astral.sh/uv/guides/tools/) and Git to open a local simulation. The first run downloads the package and its dependencies.

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.0.0 birch demo
```

Select **Start recording** and wait 9.5 seconds. Save the transfer, scrub the cameras and joints in **Episodes**, then inspect **Coverage**. A repeated replay counts once. Edit the project name and optional local logo in the upper left. Stop the local server with Ctrl+C.

![The local recorder showing two simulated cameras, state traces, the gripper and measured input rates](docs/recorder.png)

## Teach and test a transfer

Use a fresh workspace with Git and uv. The commands below use POSIX paths. The [setup guide](skills/birch/references/setup.md) lists optional dependencies.

```sh
git clone --branch v1.0.0 --depth 1 https://github.com/Exokern/birch.git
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
