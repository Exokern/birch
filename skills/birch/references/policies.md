# Decide whether and how to learn

Start with the outcome, allowed error rate, tail latency, fallback and available measurements. State which uncertainty learning is expected to reduce. Compare the strongest current solution and one simple alternative. A reproducible mechanical guide, fixed program, vision correction or classical controller can solve an industrial task without a training run.

| Conditions | Candidate | Test that could rule it out |
| --- | --- | --- |
| Repeatable part and pose with narrow variation | Fixture or deterministic program | Unseen tolerance stack or cycle-time violation |
| Visible object, known geometry and measurable disturbance | Pose estimation plus planning, visual servoing or compliant control | Occlusion, calibration drift or contact forces outside the validated envelope |
| Consistent demonstrations with explicit action labels | Behavior cloning or a sequence policy such as ACT | Failure at recovery states or quick reversals, queue latency, mismatch of action semantics |
| Multiple plausible continuations | Diffusion or discrete latent action models | Inference delay, sensitivity to sampling, unstable action transitions |
| Task changes with language and objects | A compatible pretrained generalist policy | Wrong embodiment, missing views, inaccessible weights, license or compute restrictions |
| Reward and credible dynamics with safe simulation available | Simulated reinforcement learning | Reward exploitation or failure when contact and sensor models change |

For each serious candidate, document its required observations, history, image preprocessing, language, update rate, output representation, reference frames, controller assumptions, model and code licenses, deployment footprint and version. Check the model card against the code and actual checkpoint keys. Test one offline inference. Avoid loading remote Python modules or arbitrary serialization.

Use configuration before new training. A changed command horizon, sensor remap or correct calibration can be more consequential than the model class. Keep changes separate so a gain can be attributed. A policy tested on another robot does not establish compatibility here. If a model needs inputs the operator cannot supply, revisit [recording](recording.md) or choose another approach. For a fair comparison see [selection](selection.md) and [evaluation](evaluation.md).
