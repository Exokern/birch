# Transfer and deployment preparation

Make a deployment dossier in the approved local project. Use an existing vendor runtime, ROS 2 integration or supported inference backend when it meets the measured need. Keep this skill outside all real-time and safety loops.

1. Record exact source and model revisions, artifact hashes, licenses, training split, evaluation evidence, compute and runtime dependencies. Include preprocessing, normalization, clock domains, history, coordinate conventions, output bounds and the contract for interpreting actions.
2. Compare the target installation with the tested one. Include firmware, kinematics, tool and payload, image crops, sensor placement, lighting, timing, bus quality, watchdogs, allowed envelope and independent acceptance signals. Use `project.py impact` for recorded dependencies. Check anything the graph omits.
3. Test the packaged artifact on held-out inputs. Compare numerical drift, saturation, tail latency, warmup, restart, queue behavior, missing frames and fallback triggers against the original runtime. If converting to ONNX or TensorRT, pin export settings, precision, hardware and runtime version. Re-evaluate the converted artifact.
4. Plan passive shadow evaluation with no actuation path. Define safe stop and recovery responsibilities with the qualified site owner. Preserve the previous known-good artifact and configuration. Rehearse rollback offline and verify data retention. State a rollback trigger, who observes it and how the previous result will be confirmed.
5. Record any open safety review, physical tests, independent validation and operator sign-off. Deployment approval remains with the responsible site personnel. This package neither authorizes nor performs a physical rollout.

For a second installation, separate reusable task logic and interfaces from local calibration, controller behavior and acceptance evidence. Reuse a successful skill only within its demonstrated scope. A manifest, model hash or valid schema does not prove a process can run on another machine.

## Existing Hugging Face or local policies

Look in the project for a repository ID, pinned revision or an approved local folder. If only a public ID is known, resolve the revision using an authorized Hub client. Ask for missing information only if it changes the selection. Check the producer, rights and expected robot. Keep private material out of public queries. Prefer the original supported processor and runtime. Distinguish a dataset, an inference checkpoint and a resumable training state. A missing BIRCH run record says nothing about the usability of a standard LeRobot model.

1. Inspect the local layout with `birch edge inspect MODEL` or the [standalone policy skill](skills.md). Check input names and order, camera identity and shape, state and action axes, units, absolute or delta, gripper convention, action interval, prediction horizon and processor files against independent documentation. Do not infer units from a tensor shape.
2. For the supported upstream ACT layout, prepare an explicit [input map](https://github.com/Exokern/birch/blob/v1.1.1/examples/policy/pusht.json) and use `birch infer MODEL DATASET MAP.json NEW_OUTPUT --start N --frames K`. Confirm the range belongs to a held-out demonstration. No external code, live IO or automatic fetch is needed. The optional `--save-inputs` retains a local private copy for cross-runtime testing.
3. Run a second replay on the target and compare trace files with predeclared limits. For fixed-shape ACT with the supported processors use `birch export-onnx MODEL MAP.json NEW_BUNDLE`, then `birch infer-onnx NEW_BUNDLE INPUTS NEW_TARGET_OUTPUT --expected APPROVED_SHA256` after a permitted transfer. Pin the trusted bundle digest separately in the limits. Use `birch edge compare REFERENCE/trace.json CANDIDATE/trace.json LIMITS.json`. Check the [worked comparison](https://github.com/Exokern/birch/blob/v1.1.1/docs/edge.md).
4. For a compact BIRCH training run use `birch evaluate-act DATASET RUN` and the original image handling. Do not convert a training-state folder as if it were a standard checkpoint. For another model family use its native deployment path. Distinguish unsupported from incompatible.

A result on the development machine covers that environment. Do not call it a target test. Numerical replay, task validation and the release decision require different evidence.

## Replay checks

Use `--all-episodes` to reset the native policy and start a separate delivery check for each episode. Archive `trace.json`, the original clock evidence and the receipt audits. For an automated comparison use `birch edge compare REFERENCE CANDIDATE LIMITS --strict`. Exit 3 includes both unknown and failed comparisons. A default exit 0 means the calculation completed. If disabling graph optimization affects a mismatch, repeat with new inputs under the same deadline. For the simulator-specific [PushT comparison](https://github.com/Exokern/birch/blob/v1.1.1/docs/edge.md#check-the-task-separately) test the actual behavior of both implementations.

## Resolve a Hub reference

Prefer the connected Hub client or the official [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/en/guides/cli). Keep private names and tokens local. The following calls use public identifiers. With a permitted network, resolve the correct repository type, review the license, gate and file list, and preview the exact payload. Check the installed client's help because flags change.

```sh
hf datasets info lerobot/pusht --expand sha,cardData,gated
REV=6d403b142934aaef61fc07f5eec1515c4325751f
hf models info aadarshram/act_pusht --revision "$REV" --expand sha,cardData,gated,siblings
hf download aadarshram/act_pusht --revision "$REV" config.json model.safetensors \
  policy_preprocessor.json policy_preprocessor_step_3_normalizer_processor.safetensors \
  policy_postprocessor.json policy_postprocessor_step_0_unnormalizer_processor.safetensors \
  --local-dir NEW_MODEL_DIRECTORY --dry-run
```

A dry run can create local cache metadata. The example's six files are specific to this checkpoint. An unrelated model can need different assets. Only fetch reviewed files within the authorized data and storage scope. Retain the revision and verified file digests. For a gated model have the user handle sign-in and rights acceptance on the approved machine. Distinguish inference weights from optimizer state when the user asks to resume training.
