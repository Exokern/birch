# Robot task store

Start with a task to learn what a solution would have to do and how to test it. The [engineering skills](../skills/) help investigate many different robot systems. A task entry ties an idea to a particular scene, inputs, output and acceptance test. This directory is a small, searchable index of examples and upstream references. It provides no execution service or physical approval.

## Three examples to run locally

Use a fresh checkout of the matching release. The commands run from its root with the [optional companion](../skills/birch-robotics-engineer/references/setup.md) available. The first two checks also work with standalone scripts using Python 3.11+.

| Task and manifest | Evidence | A result to investigate |
| --- | --- | --- |
| [Mobile docking](mobile-dock/robot_skill.yaml) | [Charge condition](../skills/robot-task-verification/assets/dock.json) and [six synthetic trials](../skills/robot-task-verification/assets/dock-trials.json) | Docking completion can disagree with the electrical measurement |
| [Keyed insertion](variant-latch/robot_skill.yaml) | [Two geometries](../examples/variant/geometry.json) and [recorded test fixture](../examples/variant/traces.json) | A mirrored latch moves the inspection position. Reaching the endpoint alone can hide a miss |
| [Part transfer](../examples/manifest/robot_skill.yaml) | [MuJoCo scene](../src/exokern_birch/assets/cell.xml) and [procedure](../docs/learning.md) | The fingers can reach the pose and still leave the part outside the fixture |

```sh
birch verify-task skills/robot-task-verification/assets/dock.json skills/robot-task-verification/assets/dock-trials.json
birch check latch examples/variant/geometry.json examples/variant/traces.json
birch practice ../new-transfer
birch practice ../new-transfer --verify
```

Expect two passes, one failure, two unknowns and one conflict in the docking example. The latch fixture catches false reports in `a-2` and `b-2` and leaves `b-3` open. Transfer requires the `simulation` extra and a new directory. Compare the measured part, the reference procedure and the two learned methods in the initial report. The reload check reevaluates the two learned methods.

## Find more

```sh
birch skills search insertion --kind task
birch skills show NVIDIA/isaac-cable-insertion-policy-deployment
birch skills search simulation --kind engineering
```

The [task index](../skills/birch-robotics-engineer/assets/store.json) includes links to Google DeepMind and NVIDIA examples. Inspect the exact files, required parent package, license, models, tools and operating assumptions at the source. A search or download provides no proof of compatibility. Keep sensitive project data local.

## Propose a task

1. Record the observable outcome, environment, units, clock, supported inputs, interfaces and conditions that invalidate the result. Document a false success, an incomplete observation and a regression test.
2. Provide small, shareable synthetic fixtures or a permitted upstream reference. Keep original evidence and model weights under their own data rights. Use a reviewed revision for an external link.
3. For a portable local package, include a [Robot Skill Spec](https://github.com/Exokern/robot-skill-spec) manifest with evidence level and limits. Validate the metadata independently of task testing. The three examples here were checked with [validator revision 74feef6](https://github.com/Exokern/robot-skill-spec/tree/74feef6d7dcdfa71a099cb00289a50a3f7f9bf0a).
4. Add a `kind: task` reference to the index and exercise both discovery and the offline test. See [contributing](../CONTRIBUTING.md).
