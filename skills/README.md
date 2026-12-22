# BIRCH

**Give your coding agent a robotics engineer.** BIRCH helps it find out why a robot task fails, check the fix with an independent measurement, and set up, record, train and deploy.

| Skill | Question it answers |
| --- | --- |
| [birch-robotics-engineer](birch-robotics-engineer/SKILL.md) | Where do I start, and what comes next? |
| [robot-check](robot-check/SKILL.md) | Which functions lost an input after a change? |
| [robot-task-verification](robot-task-verification/SKILL.md) | Did the task succeed, or did only the controller say so? |
| [robot-policy-deployment](robot-policy-deployment/SKILL.md) | Does the converted model still produce the same actions in time? |

You can ask, for example:

> The robot reports success, but the part isn't in the fixture. Find out why.

No physical robot has been tested yet. [All results, including the failed ones](https://github.com/Exokern/birch/blob/main/docs/validation.md)

## Install

Claude Code

```text
/plugin install birch --marketplace Exokern/birch
```

Codex, Cursor and other agents

```sh
npx skills add Exokern/birch
```

Other ways are in the [install guide](https://github.com/Exokern/birch/blob/main/docs/install.md).

## What the scripts run and load

This folder holds text guides, example data and Python scripts. The scripts need Python 3.11 or later. Installing the skills starts nothing. There are no hooks, no MCP servers and no background programs. Your agent runs a script when a task calls for it.

Most scripts read local files and print a result. These five also start other programs.

| Script | What it runs or loads | Only with |
| --- | --- | --- |
| `catalog.py` | The GitHub CLI `gh`, with your GitHub login. It sends a search term to GitHub, or downloads a skill from there into a new folder for review. | `search --github`, `stage`, `candidate` |
| `integrate.py` | `pip`, in a new virtual environment. It loads packages with fixed versions and checksums from PyPI. You can choose MCAP, MuJoCo, Rerun, Foxglove or Hugging Face Hub. A short local test follows. | `--approve` and the checksum of the plan it showed first |
| `compute.py` | One read-only command of a cloud program you already have: `runpodctl user`, `brev ls` or `hf auth whoami`. It contacts RunPod, NVIDIA Brev or Hugging Face with your login. | `--probe` |
| `choose.py` | A short local test of robotics packages you already have, such as MuJoCo, Newton or LeRobot. | `--probe` |
| `data_probe.py` | The Rerun or Hugging Face program you already have, on local test files. Usage reports are switched off. | a test of these data tools |

`edge_runtime.py` runs an exported model file on your computer with ONNX Runtime. `catalog.py activate` copies a reviewed skill into your project, again only with the checksum of the plan it showed first. It does not run downloaded files.

No script uploads your files, starts a cloud job or sends a command to a robot.

The guides also contain commands your agent may suggest, for example to install the optional BIRCH program from GitHub or to download a public model with `hf`. The permission settings of your agent decide whether it may run them. The main guide tells it to ask before anything that costs money, uses an account or involves hardware.

[Source and full documentation](https://github.com/Exokern/birch) · [Apache-2.0](LICENSE)
