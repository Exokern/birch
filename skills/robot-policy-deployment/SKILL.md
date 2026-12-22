---
name: robot-policy-deployment
description: Inspect a local LeRobot model, plan a transfer to an edge computer and compare offline inference on recorded inputs. Use for Hub checkpoints, preprocessing and axis errors, ONNX conversion, latency budgets, regression tests and rollback planning. Never connects to a robot.
license: Apache-2.0
---

# Robot Policy Deployment

Answer in the user's language. Start with the policy, deployment target, action convention, available observations, success measurement and permitted data locations. Use local files only. Never import project-provided model code, open external pickle or PT2 files, contact a controller or send outputs to actuators. Keep model licenses and permissions separate from software installation.

## Identify the artifact

- For a Hugging Face identifier resolve its producer, exact revision, file list and license. Obtain authorized files into a fresh local directory. Do not enable remote code. For a private model let the user authenticate locally. Keep tokens out of messages.
- For a standard LeRobot ACT or single-camera VQ-BeT folder run `python -I scripts/edge.py inspect CHECKPOINT`. Verify configuration, weight identity, processor files and referenced normalization statistics. No BIRCH training history is needed. Layout inspection alone does not load a model. A BIRCH training directory with `run.json` uses `birch evaluate-act DATASET RUN` instead.
- For another architecture use its reviewed native runner or exporter first. Accommodate observation history, sampling, action queues and stochastic state explicitly. Leave untested paths open. Never relabel an unsupported checkpoint.

## Compare two implementations

Define tolerances and an inference deadline before looking at the candidate. Run a known baseline and the candidate on identical withheld observation sequences. Include asymmetric states, distinct cameras, difficult cases and a deliberate channel or unit error. Keep a different run ID for each actual run.

```sh
python -I scripts/edge.py compare assets/reference.json assets/matched.json assets/limits.json
python -I scripts/edge.py compare assets/reference.json assets/altered.json assets/limits.json
```

These synthetic fixtures need Python 3.11+. The second candidate misses a deadline and reverses two coordinates at the end of a chunk. Preserve sample IDs and order, hash raw and prepared inputs, and compare all canonical steps per named axis in their declared units. See the [trace](assets/reference.json) and [limits](assets/limits.json). The optional companion uses `birch edge` for these commands.

Use the same source checkpoint identity. For a conversion, pin the reviewed export digest as `candidate_sha256` in the limits before comparison. Different preprocessing hashes require independent examination. A small floating point change can also alter a hash. An unknown result requires better evidence. Report p50, p95, p99, maximum and misses. Account separately for sensor age, transport, queue depth, jitter, controller schedule and end-to-end deadline.

## Check a sampled policy

For single-camera LeRobot VQ-BeT, keep the observed history, sampling and action queue intact. Use the [verified CPU export](https://github.com/Exokern/birch/blob/v1.10.0/docs/edge.md#single-camera-vq-bet) when a separate interpreter needs predictions without LeRobot. Check every action, reset at episode boundaries and replay in simulation. [Retest on a different CPU](https://github.com/Exokern/birch/blob/v1.10.0/docs/edge.md#check-another-cpu) with predeclared per-axis limits. Get permission before storing or transferring the private replay. Keep the manifest digest outside the bundle. PyTorch may use pickle internally. Only reopen the trusted artifact you generated from reviewed safetensors.

## Run a local ACT comparison

With the [BIRCH companion and example](https://github.com/Exokern/birch/blob/v1.10.0/docs/edge.md) use `birch infer` on reviewed local LeRobot data. Only request `--save-inputs` with permission to retain the private frames. For a suitable fixed-shape ACT model, `birch export-onnx --standalone` includes `deploy.py` with a `predict(state, images)` interface. Check `deploy_sha256` from the trusted export report before import. Treat export as unverified until replay. Distinguish sampled inputs from all frames. If supported, use `--verify-all` to check the full recording and retain the tested ONNX Runtime settings. Check the artifact against the separately retained digest and obtain permission before transferring inputs or weights.

A separate CPU target can replay **a trusted local export** with Python 3.11+, NumPy and ONNX Runtime. Review all bundle contents. A file digest alone does not establish trust.

```sh
python -I scripts/edge_runtime.py BUNDLE INPUTS NEW_OUTPUT --expected ARTIFACT_SHA256
```

Default replay uses the portable CPU provider. On compatible Macs, compare a second run with `--provider coreml-cpu` and a new output directory. This uses the [Core ML provider](https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html) with CPU kernels for unsupported operations. Check session setup time separately. Identical pixels in two named views stop the prediction. Inspect the source mapping, including the possibility of two blank frames.

Return the trace and compare it with the original on an authorized host. Use a representative sustained run on the actual target. Record software versions, thermals, power limits, lost inputs and a recoverable previous version. Even perfect numerical parity cannot establish physical success, operating safety or permission for live rollout.

For automated evaluation add `--strict` to `compare`. Exit 3 means that equivalence was not established and exit 2 identifies invalid input. The default exit code reports whether the calculation ran. For a complete local replay use `birch infer` with `--all-episodes` and inspect the per-episode delivery records. To investigate numerical drift repeat the CPU run with `--optimization disabled` in a new directory. Keep the limits unchanged, record both timing distributions and test on new inputs.
