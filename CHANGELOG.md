# Changelog

## 1.0.1

- Separate the timing evidence for a new series from a past pilot. An unmeasured sample skew now appears as unknown. Measured zero stays zero.
- Check whether evidence expires or projected drift exceeds tolerance even with continuous recording. The planner checks the requested series and the live recorder checks the minimum take before starting.
- Stop the local recorder with Ctrl+C without a traceback. An interrupted recording reopens for review and stays outside training.

## 1.0.0

First public release of BIRCH, AI Robotics Engineer.

- Portable Agent Skill with one entry point, 17 focused guides and two standalone Python scripts.
- Local project history, change impact, vendor comparison and offline checks for camera routes, mirrored parts, mobile localization and grouped data splits.
- Optional German and English recorder with project identity, MCAP, ROS 2 and JSON Lines inputs, signal and timing checks, diagnostic-only pilots and independent outcome records.
- Static reach and landmark checks, MuJoCo transfer training, saved-weight replay and a controlled position-error experiment.
- LeRobot export, grouped datasets, offline ridge and ACT training, checkpoint recovery and matched PushT simulation.

[Evidence and limitations](docs/validation.md) include cases that failed. No physical equipment was qualified. Use the locked simulation installation to avoid duplicate native libraries in the optional PushT stack.
