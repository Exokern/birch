# Plan, run and resume training

Require a verified action definition and [curated input](learning.md). Identify the task metric, grouped split, stronger existing solution, time and resource limit, failure signals and recovery method. Prefer an approved local environment. Do not submit a remote job or share data based on the presence of a credential.

## Low-cost baseline

With the companion's baseline extra, run `birch dataset DATASET` and resolve anomalies first. For an external view provide a complete map with `--groups GROUPS.json`. A multi-view file also needs `--view NAME`. The default uses the recorder's lineage if present and otherwise assumes distinct episode IDs. Confirm that assumption with the source.

```sh
birch train DATASET NEW_RUN --groups GROUPS.json --history 3 --horizon 1 --seed frozen-v1
birch evaluate DATASET NEW_RUN
```

This forecasts future actions from state history with a standardized ridge regression. It compares per-axis errors with training means and a persistence predictor that additionally knows the last command. The latter may have an information advantage. The score is an offline diagnostic. It cannot authorize closed-loop use. Inspect the saved group split, frame counts and differences after reloading numerical weights.

## Bounded visual experiment

For local RGB data with separately validated states and actions, the learning extra includes a small LeRobot ACT experiment. Images are resized to a square, scaled to [−1, 1] and paired with state at the same grid index. The target is the next action chunk. Verify that square resizing preserves the relevant information. Use a project-specific pipeline or visual preprocessing when it does not.

```sh
birch train-act DATASET RUN_A --steps 100 --seconds 120 --checkpoint-every 50
birch evaluate-act DATASET RUN_A
birch train-act DATASET RUN_B --steps 200 --seconds 120 --checkpoint-every 50 --resume RUN_A/step-00000100
```

Use the actual checkpoint path. Keep the same data, group map, seed, shapes, batch, model settings and library versions. Steps include work already completed. The optimization budget is checked between updates. Data loading, an in-flight update, saving and scoring can take additional time. Inspect disk use, loss progression and `run.json`. A successful resume must match an uninterrupted control run on the same environment. The bundled architecture is a small CPU experiment. For other training tasks, integrate a maintained training pipeline if it better fits the case.

## External compute

Before any submission, record provider, geographic and data constraints, estimated preparation and training time, instance type, quotas, storage, transfer costs, currency, maximum total spend and the person authorizing it. Configure a provider-side deadline and shutdown including attached storage, checkpoint cadence and a tested retrieval procedure. Verify cancellation and artifact persistence before scaling. Log the run ID locally without credentials. If the capability or authorization is missing, produce a local feasibility check and leave the remote run unstarted.

Keep validation separate from final assessment. Repeated tuning on a holdout converts it into development data. Report the previous run and the reason for changing model, input or budget. Continue to [evaluation](evaluation.md).

## Decide which artifact to start with

If a trained checkpoint exists, start with [deployment checks](deployment.md) before spending on retraining. If there is only a planned task, define an independent outcome and establish the minimum observation and action signals before gathering data. Use [compute checks](compute.md) if local trials establish a shortfall. For a standard deployable LeRobot policy prefer the maintained native trainer with a reviewed data split. Preserve the original training configuration, all processors, a transferable inference checkpoint and a separate recovery checkpoint. Compare a provider-supported baseline with the simplest suitable classical solution.

## Preserve compatibility with a standard checkpoint

If the user needs an ordinary LeRobot checkpoint for transfer, prefer the upstream trainer and processors. Follow the [native ACT experiment](https://github.com/Exokern/birch/blob/v1.10.0/docs/edge.md) with the learning and native extras and approved local data. Materialize a group split and pass only its train directory to `lerobot-train`. Disable remote tracking, publishing and weight downloads unless approved. Confirm the saved weights, processor assets and independent trial outcome after training. Compare against a competent existing model and a simple control before requesting more compute.
