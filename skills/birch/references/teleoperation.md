# Choose a demonstration method

Start with the intended task, available observations and permitted operating mode. Ask only for the task and demonstration method if both are still unknown. If hand guidance is proposed, check that it is already permitted by the responsible team for this exact application. Do not enable a mode or send a command. For a beginner, offer an existing recording or the local simulation while physical procedures are pending.

| Candidate | Record and distinguish | Discriminating check |
| --- | --- | --- |
| Hand-guided motion | Measured joint or tool trajectories, external inputs, operator intent markers and contact feedback | Does a trained target exist, or only motion that already happened? |
| Leader and follower | Leader references, scaling, clutch, follower command after limits, measured follower response | Compare a reference, delivered target and actual sample during saturation or delay |
| VR, SpaceMouse or joystick | Device pose or axes, origin, handedness, reset and clutch, transformations, command after filtering | Replay an axis reversal or reset without the robot and inspect continuity |
| Mobile teleoperation | Stamped speed reference, actual odometry, localization and obstacle observations | Compare reference and measured yaw rate through a turn |
| Scripted or simulated demonstrator | Policy revision, simulator state, random seed, applied command, termination reason and rewards | Hold out initial states and perturb a task variable |

For insertion, specifically record gripper demand and response, contact evidence where available, seating or latch confirmation and intervention events. A tracked joint path alone cannot establish intended grip force, target action or successful seating. See the version-specific [FAIRINO trajectory documentation](https://fairino-doc-en.readthedocs.io/4.0.1/SDKManual/PythonRobotTrajectoryRecurrence.html) as one example. Check the selected record type and additional I/O for the actual firmware.

For hand guidance without a command channel, retain the raw pilot as a diagnostic. Choose the target representation required by the controller and learning method before collecting a series. A future measured pose can be a candidate derived label if the frame, horizon, filtering, delays, constraints and independent validation are documented. It is not a recorded command. Never introduce future values into the observations. Preserve the gripper path separately.

Prefer the existing vendor recorder, ROS bag, LeRobot integration or a reviewed third-party bridge when it covers the contract. A combined control and capture project must be separated and tested offline before even considering live observation. Continue to [episode recording](recording.md).
