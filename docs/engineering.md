# Engineering from a first question

Start with the files already available. Each worked example below runs from a source checkout with the [companion installed](../README.md#teach-and-test-a-transfer). For portable use, replace `birch project` and `birch check` with `python skills/birch-robotics-engineer/scripts/project.py` and `python skills/birch-robotics-engineer/scripts/engineer.py`. Those two scripts use only Python 3.11 or later. Write new project directories outside the checkout.

## A first robot

> I have a new arm, its box and a laptop. What should I do first?

Keep an uncommissioned unit unpowered. The [onboarding guide](../skills/birch-robotics-engineer/references/onboarding.md) starts with externally visible labels, controller, cables, computer and region. It asks only for missing evidence. A model name cannot establish the power input of the unit in front of you. A mobile base may require distinct battery, charger and base identities. A qualified person on site must handle installation, protection and commissioning.

Try a deliberately incomplete example. Its controller label is unreadable.

```sh
birch project init ../first --id lab --goal "Identify the controller" --lang de --track unboxing --platform arm --demo
birch project record ../first examples/fr5/intake.json
birch project status ../first --markdown
birch project status ../first --history
```

The next step stays at identification. For another installation use a fresh project, its own ID and `--platform mobile`, `arm` or `general`. Omit `--demo` only for a real project. Never copy the sample event into a real record.

Record the source of each fact, dependency and trial in the [project history](../skills/birch-robotics-engineer/references/evidence.md). Keep evidence files under the private project's `evidence/` folder. When replacing a camera run `birch project impact PROJECT camera calibration`. The report follows recorded dependencies. An unmapped change needs investigation. Recheck the actual driver, mounts, extrinsics, timestamps and affected trials. Missing or changed evidence can reopen claims. This record supplies no motion authority.

## A camera has changed

Keep the same model requirements, ROS snapshot and recorded headers. Change only the input binding.

```sh
cd examples/camera
birch check route model.json graph.json recording.json remap.json
birch check route model.json graph.json recording.json direct.json
cd ../..
```

The valid remap reaches three messages on `/new/image`. Without it the required wrist input is missing from the declared complete inventory. This localizes the defect to the observation used to locate the part. Whether a grasp would fail remains unknown. See [input contracts](../skills/birch-robotics-engineer/references/checks.md). With the `rosbag` extra use `birch trace-ros MODEL SNAPSHOT BAG BINDING --control OTHER_BINDING` for a saved ros2-snapshot and ROS 2 recording. Inspect the publisher, message type, frame, reliability, actual subscriber name and data separately.

## Two parts, one endpoint

```sh
birch check latch examples/variant/geometry.json examples/variant/traces.json
```

The mirrored catch moves the inspection point from −6 mm on A to +6 mm on B, in the part frame. Keep A unchanged. Adjust the probe definition for B. Cases `a-2` and `b-2` reached the endpoint with a failed latch. `b-3` lacks an independent signal and remains open. The check changes the inspection location only. Mechanical clearance, retention force and a process change require separate evidence. [Regression cases](../tests/test_variant.py)

## A moving base drifts in curves

```sh
birch check fit examples/localization/turns.json
birch check fit examples/localization/pose.json
birch check fit examples/localization/ambiguous.json
```

The signed turn rates let the test distinguish a time offset of about 80 ms from a fixed yaw of about 0.020 rad in the first two synthetic cases. The third has too little rate variation. Gather independent runs in both directions at several speeds, keeping the underlying registration and time source visible. The linear approximation uses small planar errors. For a real scan check per-ray timing, deskew, slip, map registration and transforms before attributing a cause.

## Geometry or delay

Install `uv pip install --python .venv ".[kinematics]"` in the checkout. Run

```sh
birch reach examples/reach/arm.urdf examples/reach/pose.json
birch landmarks examples/camera/landmarks.json
```

The first finds a joint configuration within limits using Pinocchio and SciPy. The second fits a rigid transform on static correspondences, tests separate points, then evaluates a delay hypothesis on moving correspondences. A −6 mm Y correction removes the static error in this fixture. A 20 ms offset explains the residual under motion, including a held-out reversal. [Numerical results](evidence/landmarks.json) and [recovery experiment](learning.md#make-the-same-task-fail). A geometric fit cannot verify sensor clocks.

With authorization to download the two pinned public robot descriptions, run `python evaluations/reach_models.py ../models --fetch`. The [reported model checks](evidence/reach.json) include FR5 and UR5 targets with a separate tool offset. An unsuccessful search leaves reachability open. Every solution needs further checks for scene geometry, collision, singularities, swept motion, cables, loads and installation-specific limits. [Guide to model conventions](../skills/birch-robotics-engineer/references/integration.md)

## Choose a tool

```sh
birch check compare examples/selection/candidates.json
```

Start with the incumbent and current [primary sources](../skills/birch-robotics-engineer/references/sources.md). Look outside that list. Verify access with a small test, then compare the same acceptance cases and costs. The example ranks a reuse option. The [brand-swap tests](../tests/test_selection.py) also exercise a missing interface and an open decision. A score cannot rescue a failed mandatory check. A new product requires evidence that configuration, an adapter or a contribution to an existing tool cannot meet the need at reasonable lifetime cost.

[Record observations](recording.md) · [Evidence and limits](validation.md) · [Home](../README.md)
