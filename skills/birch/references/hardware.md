# Inspect the actual system

Make a compact inventory from the latest record, model files, labels, manifests, approved exports and observed signals. Preserve the original manufacturer's names. Record the evidence source and date. Redact access tokens, full serial numbers and site identifiers from anything shared.

| Item | What changes the design |
| --- | --- |
| Platform and controller | Exact variant, hardware revision, firmware, operating system, fieldbus, control responsibility, licensed options |
| Mechanism and work area | Joint order, travel and load limits, payload including cables, tool centre point, reachable volume, obstruction and fixtures |
| Tool and I/O | Requested command, actual feedback, grasp or process confirmation, calibration, fault indication and electrical interface |
| Perception | Optical frame, intrinsics, distortion, extrinsics, resolution, exposure, depth units, clock domain and latency |
| Host | CPU, memory, accelerator and drivers, disk, OS, Python ABI, ROS distribution, installed SDK and network boundary |
| Mobile system | Base and odometry frames, footprint, localization source, brakes, energy source and docking interface |

Distinguish **reported**, **documented**, **available in a recording**, **observed now**, **missing from a verified inventory**, **conflicting** and **unverified**. A package import proves availability of that library. Only a fresh, correctly typed sample from an authorized source supports a live signal claim. Check its identity against the hardware record. Do not turn a missing permission, stale frame or inaccessible topic into a diagnosis of device failure.

## Match the interface

1. Start from the vendor's exact hardware and firmware matrix. Check OS, SDK, supported message versions, network topology, license, maintained branch and documentation for the installed revision. See [sources](sources.md). A ROS index entry is a discovery lead.
2. Prefer an existing export or an already isolated telemetry stream. For a live source obtain explicit scope for the host, devices, interface and observation period. Restrict the connection to named streams. Even read access can affect a controller or expose plant data. Avoid discovery sweeps and arbitrary default addresses.
3. Inspect startup and shutdown effects of any third-party library. A constructor or recording script may send commands, change modes or claim control. Keep such code away from a live machine. Validate conversions with a fixture that swaps two joints, reverses a gripper and delays a camera.
4. If the optional companion is installed, `birch doctor` checks dependencies and the included demo. It never scans hardware. Use [the recorder](recording.md) for observed rates and [checks](checks.md) for a file-based diagnosis. Offer an isolated local install only within the user's authorized workspace.

Examples of distinct paths are [Universal Robots RTDE](https://www.universal-robots.com/articles/ur/interface-communication/real-time-data-exchange-rtde-guide/), [Franka compatibility tables](https://frankarobotics.github.io/docs/compatibility.html), [FAIRINO status feedback](https://fairino-doc-en.readthedocs.io/latest/SDKManual/PythonRobotStatusFeedback.html) and [Clearpath's Husky A300 manual](https://docs.clearpathrobotics.com/docs_robots/outdoor_robots/husky/a300/user_manual_husky/). Verify a read-only telemetry path for the individual system. None of those references establishes a tested EXOKERN device driver.
