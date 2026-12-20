# Mechanics, planning and simulation

Start with the user's process. For a concept with no hardware, identify the tolerance stack, critical access, support, process force, handling variability, environment and cycle-time budget. Ask for a dimensioned drawing or one reference scale before treating photograph geometry as metric. Compare a fixture, part redesign, simpler mechanism and software changes on the same task.

## Plan a change

1. Preserve the old part, tool, calibration, path, controller settings and acceptance result. Identify what changed in the new variant. Check geometric symmetries, keying, tolerances, tool access, approach and withdrawal, local obstructions and failure recovery.
2. Write the transform chain with units and direction. For column vectors, a point expressed in camera coordinates maps to the base by `p_B = T_B_T · T_T_C · p_C` for a tool camera. Specify timestamp, handedness, quaternion order and whether the pose describes flange or tool centre. Test with one independent landmark and the inverse round trip.
3. Check approach, critical segment, process pose and withdrawal. Use the actual calibrated model, joint limits, seed configurations, tool offset, attached geometry and scene. Inspect singularities, joint jumps, collisions along interpolated paths, cable limits, payload and dynamic demands. An inverse kinematics solution at one point is only a candidate. Preserve a failing seed and the smallest change that flips the result.
4. Use the existing CAD or controller model when adequate. For kinematics and collision studies consider [MoveIt](https://moveit.picknik.ai/main/index.html), [Pinocchio](https://github.com/stack-of-tasks/pinocchio) with a geometry backend, or the manufacturer's offline tools. Choose a simulator only when the modeled effect matters. Record omitted effects and compare against measurements where possible.
5. Compare process acceptance on matched old and new parts. Reserve unseen parts or runs before selecting a change. Include a negative control that reaches the same endpoint with a failed process and one missing independent sensor. Keep the final physical qualification open until independently measured.

## Static reach check

For an expanded URDF with fixed and independently bounded revolute or prismatic joints, the optional companion can run `birch reach MODEL.urdf POSE.json` with the kinematics extra. Start from the [two-axis example](https://github.com/Exokern/birch/tree/main/examples/reach). Use the target pose in the named base frame and the tool pose relative to the named tip. Positions are in metres, angles in radians and quaternions in x, y, z, w order. For free orientation set the target's `xyzw` to null and omit the orientation tolerance. A seed uses named joint values in the same units as the model. Do not substitute a similarly named robot or a different TCP.

The calculation uses Pinocchio and SciPy with explicit joint ranges on this chain only. Confirm the task's actual limits, inspect the remaining margin, verify the transform with a known pose and repeat with the tool removed or the target perturbed. A witness establishes static model fit within tolerance. A failed bounded search leaves reachability open. Link meshes, unselected branches, collision, singularities, swept volume, payload, cables and control limits require separate checks. Never send a calculated configuration to a device.

## Mirrored latch example

With the same outside contour and a mirrored catch, examine the inspection region as well as insertion direction, clearance and actual retention. In the supplied fixture the relative latch coordinate changes from −6 to +6 mm. The testable patch is a variant-specific probe definition, not an automatic 12 mm robot motion. Run [the latch check](checks.md) to distinguish confirmed, rejected and open observations. An endpoint flag is insufficient. Re-evaluate the old variant and previously unseen traces using the same physically meaningful rule.

## Other embodiments

For a mobile platform include turning envelope, load overhang, localization uncertainty, traction, stopping behavior and temporarily occupied space. For a custom mechanism include coupled joints and actuator limits. When transferring between robots, compare semantics such as end-effector conventions, achievable force, command delay and tool feedback before reusing any trajectory. See [deployment](deployment.md).
