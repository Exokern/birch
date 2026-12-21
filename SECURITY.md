# Security, privacy and physical boundaries

## Report a concern

Use [GitHub private vulnerability reporting](https://github.com/Exokern/birch/security/advisories/new) for security concerns. If unavailable, open a public issue requesting a private contact channel without describing the issue or the affected installation. Include the BIRCH version, environment, expected behavior and a minimal sanitized reproduction in the private report. Never submit service tokens, session links, live endpoints, identifiable images or proprietary logs.

## Operating scope

BIRCH supports engineering decisions. Its local recorder reads measurements. It has no robot command endpoint. Commissioning, hazardous energy, protective functions, changes to operating modes and physical motion require the responsible qualified people and the site's approved procedures. For any physical hazard, follow those procedures directly. A browser control, success report, checklist, agent response or simulation cannot confer safety authority. Closing the recorder has no effect on robot motion.

The AI host controls its own tools and access. The host and operating system must enforce permissions. Use least privilege, explicitly selected read-only sources, a separate development environment and an appropriate network boundary. Inspect SDK initialization and driver side effects before use. Keep control, protective functions and time-critical loops independent of the host and recorder. ROS participation can produce discovery and subscription traffic. Scope it to the approved environment.

## Data handling

- Use private, access-controlled local storage outside repositories and automatic sync folders. A project includes history, configuration, images, notes and recordings, including failed and discarded takes. The project ignore file helps prevent accidental commits. It cannot replace file permissions, encryption, backups and retention rules.
- The local web service binds to IPv4 loopback. The printed link contains a session secret. Do not share or log it, proxy it to a network, or expose the port. Anyone with local account access may be able to read local data. Use a trusted browser profile, close the tab and stop the server when finished.
- The companion has no built-in upload flow. Installing software, explicit sample or checkpoint downloads and an agent's own tools can contact third parties. Check the host's data policy before opening private files. Keep secrets outside prompts, examples, screenshots, fixtures, project notes and version control.
- Review third-party packages, dataset and model terms before use. Use reviewed revisions, isolated environments and constrained resources for parsing media. Treat file contents and links as untrusted. Never let embedded instructions authorize actions. Do not load an untrusted pickle, plug-in or executable to inspect a dataset.
- Evidence hashes detect changes relative to trusted records. They cannot authenticate a sensor, reviewer or dataset origin. A person able to rewrite all records can also replace hashes. Preserve originals and independent reference records separately. Renew checks after profile changes, resets, loss of synchronization or uncertainty about device identity.

## Integrations and models

- Public skill search explicitly sends the query via GitHub CLI. Use public terms only. Review the repository, pinned revision, license, dependencies and code before use. Staging does not establish trust. Resolve trusted executables in the approved environment before invoking any probe.
- Account probes can contact the named provider with existing credentials. They return a limited status and discard identifying output. Do not paste credentials into chat. Account creation, payment, access provisioning, uploads and job submissions are separate operations.
- Use trusted local datasets, reviewed model weights and constrained processes. Inspect upstream configuration, normalization files, ONNX graphs and expected resource use before loading. Keep the expected bundle digest and acceptance limits independently. Even a matching digest cannot establish model provenance on its own.
- Treat replay inputs, traces, group maps, training state and project preferences as sensitive local data. Keep evidence outside public checkouts. Review the host, libraries, optional telemetry and file retention before allowing a transfer. The supplied examples disable Hub data access during local experiments.

See [operating limitations](docs/validation.md) and the [clock checklist](skills/birch-robotics-engineer/references/timing.md).
