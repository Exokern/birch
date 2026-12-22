# BIRCH · AI Robotics Engineer

[![Tests](https://github.com/Exokern/birch/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Exokern/birch/actions/workflows/tests.yml) [![Version](https://img.shields.io/github/v/release/Exokern/birch?label=version&color=477B95)](https://github.com/Exokern/birch/releases/latest) [![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-477B95)](LICENSE)

**Give your coding agent a robotics engineer.** BIRCH helps it find out why a robot task fails, check the fix with an independent measurement, and set up, record, train and deploy.

[Install](#install) · [What you can ask](#what-you-can-ask) · [What has been tested](#what-has-been-tested) · [Deutsch](docs/de.md)

![Two simulated arms place the same connector and both reach the target. With the position 6 mm off, the connector sits crooked. After the correction it is seated.](docs/assets/hero.gif)

**The arm reached its target every time. The connector was never seated.** In this simulation the position estimate is 6 mm off, and 0 of 8 connectors end up seated. BIRCH's landmark check finds the offset from reference points. After the correction, the same model seats 8 of 8. [Run it yourself](docs/guide.md#run-the-connector-case), no robot needed.

## Install

Claude Code

```text
/plugin install birch --marketplace Exokern/birch
```

Codex, Cursor and other agents

```sh
npx skills add Exokern/birch
```

Pinned versions, GitHub CLI and ZIP files are in the [install guide](docs/install.md).

<details>
<summary>GitHub CLI, pinned to v1.2.0</summary>

```sh
# Codex
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent codex --scope project

# Claude Code
gh skill install Exokern/birch birch-robotics-engineer@v1.2.0 --agent claude-code --scope project
```

</details>

## What you can ask

> The robot reports success, but the part isn't in the fixture. Find out why.

> I unpacked my first robot arm. Here are the photos and the packing list. Identify the controller and plan the first checks.

> My wrist camera changed. Show me which input broke.

> Train a policy from my recordings and check the exported model on new starts.

More starting points are in the [guide](docs/guide.md).

## What is inside

| Skill | Question it answers |
| --- | --- |
| [birch-robotics-engineer](skills/birch-robotics-engineer) | Where do I start, and what comes next? |
| [robot-check](skills/robot-check) | Which functions lost an input after a change? |
| [robot-task-verification](skills/robot-task-verification) | Did the task succeed, or did only the controller say so? |
| [robot-policy-deployment](skills/robot-policy-deployment) | Does the converted model still produce the same actions in time? |

**Use the best. Connect what exists. Build what's missing.** BIRCH starts from your project, compares existing tools without favoring ours, and builds something new only when nothing fits.

<a id="try-the-recorder-without-a-robot"></a><a id="teach-and-test-a-transfer"></a>An optional companion records and replays robot data on your own computer. With [uv](https://docs.astral.sh/uv/) installed, this opens a simulated session:

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.2.0 birch demo
```

[![The local recorder with two simulated cameras and state traces](docs/recorder.png)](https://github.com/Exokern/birch/releases/download/v1.2.0/birch-recorder.mp4)

The [guide](docs/guide.md#try-the-recorder) explains the controls. The experiments in the docs run from a [source checkout](docs/install.md#source-checkout).

## What has been tested

| Check | Result | Basis |
| --- | --- | --- |
| [Connector transfer, position 6 mm off](docs/evidence/recovery.json) | 0 of 8, after correction 8 of 8 | Simulation |
| [Pick and place with an exported model, new starts](docs/guide.md#a-complete-project-without-hardware) | 50 of 50, a zero controller 0 of 50 | Simulation |
| [Converted ACT model against the original](docs/validation.md#training-and-edge-replay) | Seven mismatches in 161,100 predicted steps, none after one runtime setting | Replay of simulated recordings |

No physical robot has been tested yet. [All results, including the failed ones](docs/validation.md).

**Operating boundary.** The companion reads observations. It provides no physical robot command, commissioning, safety change or hardware deployment endpoint. A professional responsible for the installation must assess those steps on site. Hardware compatibility and physical performance remain unverified. Local files may contain sensitive images and identifiers. Check what your AI host transmits before granting access. See [security and data handling](SECURITY.md).

[Contribute](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · [Notices](NOTICE) · Also by EXOKERN: [ROS 2 Robot Drivers](https://github.com/Exokern/awesome-ros2-robot-drivers), [Robot Skill Spec](https://github.com/Exokern/robot-skill-spec)
