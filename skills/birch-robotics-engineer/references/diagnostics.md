# Isolate a fault

Report the expected effect, observed effect, last known good run and scope. Freeze the original measurements and configuration. Prefer read-only tests. Use vendor diagnostics and exact version release notes first. Issue threads and failure catalogs suggest hypotheses, never ground truth. Ask for sanitized excerpts when raw logs are sensitive.

1. Reproduce on a known input. Mark where the last correct observation becomes incorrect across acquisition, naming, timing, transformation, planning, control, tooling, physical outcome and acceptance.
2. Write at least two competing explanations with different predictions. Select the cheapest safe observation that distinguishes them. Change one variable per test. Record a result that would refute the preferred explanation.
3. Implement the smallest supported change in an offline copy. Test the original failure, a negative control and prior behavior. Preserve the failed hypothesis. Escalate an unresolved safety fault to the responsible site team.

## Examples

**Camera replaced.** Inventory actual publishers, subscribers and final resolved bindings. Consider namespaces, remaps, message and encoding, QoS, optical frame, time domain, intrinsics, exposure and model preprocessing. Use the same recording with a valid remap and without it. Only a proven absent publisher in a complete inventory supports a missing-input result. Trace impact through declared dependencies. A name change does not prove the grasp failed. See [route and impact checks](checks.md).

**Gripper stopped responding after an update.** Inspect client, server and controller versions, negotiated action, service or topic types, names, units, lifecycle, status, interlocks, timeout and result fields. Compare recorded demand, output acknowledgement and independent jaw feedback. Exercise success, rejection, timeout and stale feedback with a simulator or fake controller. Never bypass an interlock to test a theory.

**Every second pick fails.** Compare repeated parts and odd/even cycles conditional on initial pose, tray slot, temperature, reset state, timestamp drift and fresh image or grasp feedback. Check stale buffers, action queues and retained offsets after reset. Replay from clean and carried state. A periodic correlation needs a counterexample before changing a component.

**Offset grows in a turn.** Use stationary, slow and fast left and right turns with independent pose references. Establish the sign of bearing residual first. Compare a constant mounting yaw with a latency term proportional to signed angular rate. Reserve complete drives. If the rate barely changes, leave the causes unresolved. Check scan timing, motion compensation, wheel slip, map error and translation before moving any calibration. The [planar fit](checks.md) consumes derived residuals and cannot determine every cause from raw scans.

**Reachable but off target.** Check a static landmark and repeat under motion. A constant rotation at rest suggests a different check from a displacement that reverses with velocity. Test depth scale, lens distortion, interpolation and extrinsic calibration independently. Use held-out points and report residuals by distance and direction.

With the kinematics extra, `birch landmarks POINTS.json` compares an existing transform with a rigid fit of corresponding 3D positions. See the [generated example](https://github.com/Exokern/birch/blob/v1.10.0/examples/camera/landmarks.json). The convention is target = rotation applied to source + translation. Use metres, unit quaternions in x, y, z, w order and independent fit and test points distributed throughout the working volume. Reserve uncertainty from the permitted residual. A planar set gives limited depth evidence. Use appropriate camera calibration tools for image points, lens parameters or hand-eye calibration.

For the optional motion test provide independently measured target-frame velocity in m/s and a reference position at the comparison time. Check opposing directions and varied speeds in both partitions. The simple fit assumes locally constant velocity. A residual proportional to velocity can also arise from pipeline or filtering delay. Verify any inferred timing hypothesis with the [clock checklist](timing.md). Test a supported correction in a copy and repeat the original regression case before recommending any change.
