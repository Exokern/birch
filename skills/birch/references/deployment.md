# Transfer and deployment preparation

Make a deployment dossier in the approved local project. Use an existing vendor runtime, ROS 2 integration or supported inference backend when it meets the measured need. Keep this skill outside all real-time and safety loops.

1. Record exact source and model revisions, artifact hashes, licenses, training split, evaluation evidence, compute and runtime dependencies. Include preprocessing, normalization, clock domains, history, coordinate conventions, output bounds and the contract for interpreting actions.
2. Compare the target installation with the tested one. Include firmware, kinematics, tool and payload, image crops, sensor placement, lighting, timing, bus quality, watchdogs, allowed envelope and independent acceptance signals. Use `project.py impact` for recorded dependencies. Check anything the graph omits.
3. Test the packaged artifact on held-out inputs. Compare numerical drift, saturation, tail latency, warmup, restart, queue behavior, missing frames and fallback triggers against the original runtime. If converting to ONNX or TensorRT, pin export settings, precision, hardware and runtime version. Re-evaluate the converted artifact.
4. Plan passive shadow evaluation with no actuation path. Define safe stop and recovery responsibilities with the qualified site owner. Preserve the previous known-good artifact and configuration. Rehearse rollback offline and verify data retention. State a rollback trigger, who observes it and how the previous result will be confirmed.
5. Record any open safety review, physical tests, independent validation and operator sign-off. Deployment approval remains with the responsible site personnel. This package neither authorizes nor performs a physical rollout.

For a second installation, separate reusable task logic and interfaces from local calibration, controller behavior and acceptance evidence. Reuse a successful skill only within its demonstrated scope. A manifest, model hash or valid schema does not prove a process can run on another machine.
