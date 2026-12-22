# Define the verdict before running

Specify the unit of evaluation, success event, independent sensor or oracle, time horizon, failure categories, intervention policy, missing-data handling, representative strata and limits. Define a regression set, including what worked before. Freeze the selection and preprocessing before evaluating unseen units.

- A reached pose can coexist with an unseated connector. Check latch evidence and independent seating or functional tests where required.
- Low prediction error under recorded observations does not establish recovery under the policy's own errors. Evaluate closed-loop success separately in an appropriate simulator or independently operated test.
- Compare on matched inputs, identical reset states, the same stop rule and budgets. Log version, dropout, random seed, inference delay, controller update cadence, clipping, contacts and outcome. A timeout is an outcome. Keep censored or unobservable trials visible.
- Report numerators, denominators and independent units. Break results down by conditions. With zero failures in n independent representative trials, the one-sided 95% binomial upper bound for failure probability is `1 − 0.05^(1/n)`. For 1,000 such trials it is about 0.30%. Correlation and missed failures invalidate that interpretation. Choose the sample from the decision, severity and tolerated uncertainty.
- Keep data, simulation, bench and monitored operation as separate evidence levels. Name which additional measurement could overturn the verdict.

## Check modeled joint positions

Inspect the state at reset and between policy observations. For MuJoCo, use [JointTrace](../scripts/motion.py) on an existing simulation. From the skill directory, run this around the simulator's own single-step loop, with its planned number of integration steps. Keep the existing controller schedule.

```python
from runpy import run_path

JointTrace = run_path("scripts/motion.py")["JointTrace"]
trace = JointTrace(model, data, steps=n_steps)  # immediately after reset
for i in range(n_steps):
    # Apply the existing simulation inputs for this step.
    mujoco.mj_step(model, data)
    trace.observe()
limits = trace.report()
```

Use a fixed model and timestep. Sample 0 is the reset. For an episode that ends on an event, set `steps=None` at reset. Call `trace.report(executed_steps=count)` immediately after termination. Take the count from the simulator's integration steps, independently of the samples. One policy action may span many steps. Leave `complete` false if the count is unknown. A fixed plan cannot be shortened in the report.

In a shared scene, keep the overall result and inspect `limits["roots"]`. Each entry groups non-free joints by MuJoCo root body ID. Map `joint_ids` to the intended assembly, including passive joints and fingers. A tree may include a mounting axis or share a base with another device. Compare `checked_ids` with the required joints and flag missing coverage. Match excursions by joint ID. A fixture can exceed its range while the arm stays within its own limits.

`within_declared` covers sampled hinge and slide positions with enabled ranges. Review `without_range` and `unsupported` separately. Inspect the first and largest excursions in radians or model length units. MuJoCo limits can be soft. Preserve raw excess before applying a justified tolerance. Check task success, contacts, speed and forces separately.

## Reproducible simulation check

With an approved installation of the optional PushT dependencies, compare public policies on the same initial states. The explicit `--fetch` option downloads about 365 MB of pinned public files. Omit it when weights are present. No data is uploaded. Use the [recorded experiment](https://github.com/Exokern/birch/blob/v1.10.0/docs/validation.md) for versions and scope.

```sh
birch compare-pusht MODELS RESULTS --steps 300 --seeds 17860 17861 17862
birch verify-pusht RESULTS
birch simulate-pusht PUSHT_DATASET ACT_RUN --steps 300 --seeds 17860 17861 17862
```

The matched task is peak T-block overlap strictly above 95% in the Gymnasium environment. The full horizon and performance by step 150 are reported separately. Use the comparison's MCAP recordings for diagnosis. Its saved images are the inputs to each decision. Terminal success comes from the environment measurement after the step. A successful synthetic episode proves neither generalization nor physical reliability.

`verify-pusht` replays saved actions with new environment resets. Compare the recorded images, state and outcome for every step. It cannot authenticate the model behind an action or reproduce inference latency. Use separate seeds and `--purpose demonstrations` when collecting training examples. Keep evaluation episodes out of the training set.

## Replay a LeRobot evaluation

If a project contains `eval_info.json` and `recordings/PushT-v0_0`, keep the original files. Use the existing checkpoint's evaluation even if the model is outside the BIRCH catalog. In a [locked source checkout](https://github.com/Exokern/birch/blob/v1.10.0/docs/validation.md#native-lerobot-recordings), select the small replay group. No model or training packages are required.

```sh
UV_PROJECT_ENVIRONMENT=.venv-replay uv sync --locked --no-editable --python 3.13 --group pusht-replay
.venv-replay/bin/birch verify-pusht --lerobot EVAL_DIR
```

Append other directories with the same seeds in the same order to compare them. Keep the matching checkpoint revisions, evaluation command and preprocessing settings separately. With only a summary or video, leave the result unverified. To record, use `lerobot-eval --eval.recording=true` with explicit seeds and a fresh output directory. On LeRobot 0.7.1 use one batch within memory limits or review the [upstream recording fix](https://github.com/huggingface/lerobot/pull/4538).

A completed replay can have zero successes. Inspect `initially_solved`, the stationary control, the peak geometric coverage and targets outside the action space. A reward of 0.99 can still miss the target. Keep the videos and checkpoint identity separate from this numeric check. For another simulator, use its reset, recording contract and independent outcome measure.

## Test an idea from a paper

The [ACT paper, Fig. 8a](https://arxiv.org/pdf/2304.13705#page=10) compares different trained chunk sizes. For an existing policy ask a narrower question. With its weights and 100 predictions fixed, does reobserving earlier improve task success? [LeRobot's queue](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/policies/act/modeling_act.py#L97-L126) permits that change.

```sh
birch compare-pusht MODELS NEW_RESULTS --policies act_pusht --act-execute 10 --seeds 17860 17861 17862
birch verify-pusht NEW_RESULTS
```

Use the simulation installation and reviewed weights above. `--act-execute N` adds a matched evaluation of the first N actions per prediction. The original policy and stationary control remain in the run. Check clipping, contact and latency alongside success. Choose N on development starts. Test that choice on unseen starts before recommending it. This tests an inference setting in simulation. It does not replicate training or qualify a robot.

## Evaluate the assistant too

Use the same host model, authorized tools, prompt, inputs and resource limits with and without the skill. Keep the rubric and unfamiliar cases outside the agent workspace. A separate reviewer scores missed defects, unnecessary development, unsupported claims, reproducibility, regressions, human help, elapsed time and compute. Test three tool decisions with anonymized brands, then swap only the branding. The technical choice should remain stable. Distinguish a deterministic script test from behavioral evidence about an agent.
