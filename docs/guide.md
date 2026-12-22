# Guide

What to ask BIRCH, a case to run yourself and what happens at each starting point. Follow the [install guide](install.md) first.

[Run the connector case](#run-the-connector-case) · [Start where you are](#start-where-you-are) · [A complete project](#a-complete-project-without-hardware) · [Choosing tools](#let-birch-choose-or-choose-yourself) · [Recorder](#try-the-recorder) · [Your system](#work-on-your-system) · [Home](../README.md)

## Run the connector case

This is the case from the start page. A simulated arm places a connector. It believes the connector is 6 mm away from its real position. You need Git, [uv](https://docs.astral.sh/uv/) and a macOS or Linux shell.

```sh
git clone --branch v1.10.0 --depth 1 https://github.com/Exokern/birch.git
cd birch
uv venv --python 3.13 .venv
. .venv/bin/activate
uv pip install ".[simulation,kinematics]"
birch practice ../transfer
python evaluations/placement_recovery.py ../transfer
```

The end of the output counts the seated connectors in eight new starts.

| Method | Before | After the correction |
| --- | ---: | ---: |
| `reference`, a geometric procedure | 0 | 8 |
| `regression`, the model fitted to the demonstrations | 0 | 8 |

Each single result also says `"reached": true`, before and after. The arm was at its target every time. Only a separate measurement of the part shows the failure.

Render one failed attempt and open it in the browser. Stop the viewer with Ctrl+C.

```sh
birch practice ../transfer --render ../miss.mcap --trial 1 --method regression --offset-mm 0 6
birch replay ../transfer ../miss.mcap
```

The reference points in this case are synthetic and free of noise. The result holds for this simulated cell and says nothing about a real camera. The [learning guide](learning.md#make-the-same-task-fail) explains the experiment. The files hold [the correction for each start](evidence/recovery.json) and [all 216 trials with other offsets](evidence/offsets.json).

## Start where you are

> BIRCH, I unpacked my first robot. Help me identify the controller and plan the first checks. I have the packing list and photos.

> My wrist camera changed. Check the recording, topic names and remaps. Show which input actually broke.

> Before I collect demonstrations, check the clocks, camera exposures, gripper feedback and action labels. Tell me which evidence is missing.

| Ask in chat | What to expect |
| --- | --- |
| “Pick X from Y.” | Check the named object, source, current scene and ambiguity. [Preview or simulate](../skills/birch-robotics-engineer/references/requests.md) without moving equipment. Dictation depends on the host |
| “Teach this task from my demonstrations.” | Inspect timestamps and action labels, keep original sessions together and compare existing methods with a [local training run](learning.md) |
| “I have a model on Hugging Face. Will it run on my edge computer?” | Inspect the exact artifact and perform [offline comparison on held-out inputs](edge.md) for compatible checkpoints |
| “Can I train on RunPod, NVIDIA Brev or Hugging Face Jobs?” | Check [access, budget and recovery](../skills/birch-robotics-engineer/references/compute.md). No job is submitted by the included tools |

## A complete project without hardware

> Teach the simulated arm in FetchPickAndPlace-v4 to lift a block and reach its target from demonstrations you record on this laptop. Fix any failures and verify the exported ONNX model on new starts without the training packages.

The first Codex session used 98 demonstrations. Its model reached the target on [50 of 50 starts](evidence/fetch-01.json). The torso started 37.33 mm below its modeled limit. Moving the torso and its hand reference just inside the range reduced that result to [0 of 50](evidence/fetch-01-lift.json) with the same model and goals.

[Rebuild the corrected example on a CPU](../examples/fetch/README.md) from a source checkout containing `examples/fetch`. It records new demonstrations, trains a new model and tests its export at four heights. It checks that the cube actually leaves the table and that the joints stay in range. Release and stable placement remain untested. See [the comparisons and their limits](validation.md#fetch-demonstration-and-reset-sensitivity).

## Let BIRCH choose, or choose yourself

Start with your goal. BIRCH checks the existing project and recommends a next step. You can keep your tools or choose simulation, learning and compute independently. A local MuJoCo experiment can coexist with LeRobot. A project using Isaac Sim, Isaac Lab, Gazebo or another environment can keep it. Recording or training from existing data may need no simulator.

With the companion installed, try `birch setup --guided` or ask your agent to run `birch setup --goal train --workspace PROJECT`. [How the choice works](decisions.md)

## Try the recorder

The optional companion runs on the computer that holds the data. This command uses [uv](https://docs.astral.sh/uv/guides/tools/) and Git to open a local simulation. The first run downloads the package and its dependencies.

```sh
uvx --python 3.13 --from git+https://github.com/Exokern/birch.git@v1.10.0 birch demo
```

1. Select **Start recording** and wait 9.5 seconds.
2. Save the transfer.
3. Scrub the cameras and joints in **Episodes**.
4. Inspect **Coverage**. A repeated replay counts once.

Edit the project name and optional local logo in the upper left. Stop the local server with Ctrl+C. For your own data, continue with [recording and review](recording.md).

## Work on your system

| Starting point | What BIRCH can do with the right access |
| --- | --- |
| A first arm, mobile base or custom mechanism | [Identify the kit and controller](../skills/birch-robotics-engineer/references/onboarding.md), track open checks and keep a [local project record](../skills/birch-robotics-engineer/references/evidence.md) |
| A design, new part or hardware change | [Check reach, calibration, mirrored variants, ROS inputs and timing](engineering.md) |
| A ready observation interface | [Check clocks before capture](../skills/birch-robotics-engineer/references/timing.md), record a pilot, review MCAP, diagnose missing signals and measure storage needs |
| Existing files or running software | [Read ROS 2 bags, selected topics or a JSON Lines stream](recording.md) |
| Training data | [Inspect images and actions, keep original demonstrations together and train locally](learning.md) |
| A policy or existing controller | [Compare alternatives on matched trials](validation.md) and prepare a [deployment review](../skills/birch-robotics-engineer/references/deployment.md) |

BIRCH is vendor-neutral. It considers the existing solution alongside commercial, open and custom alternatives. Verify the actual device, driver and version. The [source index](../skills/birch-robotics-engineer/references/sources.md) is a starting point, and [selection guidance](../skills/birch-robotics-engineer/references/selection.md) explains when a small adapter or a new component is justified.

Find existing [engineering skills](../skills/birch-robotics-engineer/references/skills.md) and browse the [task store](../store/) for specific examples such as insertion, docking and transfer. Each entry has its own evidence and limits.

[Install](install.md) · [Evidence and limits](validation.md) · [Security and data handling](../SECURITY.md) · [Home](../README.md)
