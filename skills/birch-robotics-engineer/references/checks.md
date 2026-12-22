# Portable checks

Run [engineer.py](../scripts/engineer.py) with Python 3.11+ from the skill directory. It needs no package install, network or controller. Each input is a UTF-8 JSON file. Use the full, authorized paths. With the optional companion replace `python scripts/engineer.py` with `birch check`. Reports include input hashes, script hash and an offline evidence label.

A zero command exit means the calculation completed. Inspect the result for failure, uncertainty or an open decision. Preserve the reports locally. See the [worked inputs](https://github.com/Exokern/birch/tree/v1.10.0/examples).

Use `python scripts/engineer.py dataset-reports RDQ_JSON DOCTOR_JSON` to [review two local LeRobot reports](learning.md#reconcile-lerobot-reports) before filtering demonstrations.

## Trace one camera input

`python scripts/engineer.py route MODEL GRAPH RECORDING BINDING`

- MODEL has `function`, `input`, requested absolute `topic`, fully qualified `type`, expected `frame_id` and requested `reliability`.
- GRAPH is a JSON snapshot with `snapshot_version` 1 and `topics` keyed by absolute names. Each needs `types` and `publishers` keyed by node, including the offered `reliability` as `best_effort` or `reliable`. For a YAML source use a safe parser and preserve the original.
- RECORDING is an ordered array of observed headers with `topic`, `frame_id` and nonnegative integer `stamp_ns`.
- BINDING gives final absolute one-hop `remaps` for this consumer. An empty object inside `remaps` means verified direct binding. An absent mapping field means unresolved configuration. Set `inventory_complete` to true only for a verified complete publisher inventory.

Test the same capture and graph against two bindings. This narrow check omits several QoS policies, content, extrinsics, subscription delivery and runtime behavior. Ambiguous publishers and conflicting evidence need investigation. To estimate which recorded trials depend on a device, use [project.py](../scripts/project.py) with `impact PROJECT FACT`. Verify actual functional impact separately.

## Check a keyed variant

`python scripts/engineer.py latch GEOMETRY TRACES`

GEOMETRY contains a nonempty list `path_mm` of XYZ triples, `reference_variant`, `probe_tolerance_mm` and `parts` keyed by variant with `width_mm` and signed `latch_x_mm`. Each trace has a unique `id`, `variant`, boolean `end_reached` and `signals` array with `x_mm` and `locked` true, false or null. All positions must share one known frame. Missing or contradictory readings stay open. The computed shift applies only to the inspection probe.

## Separate timing from yaw

`python scripts/engineer.py fit DRIVES`

Supply positive `max_error_rad`, `min_rate_span_rad_s` and `runs`. Each independent run needs a unique `id`, `set` of `fit` or `holdout`, signed `omega_rad_s` and `bearing_error_rad`. For small planar errors the approximation is `error ≈ yaw + rate × time_offset`. Keep fit and holdout drives separate. Require a meaningful spread of rates and test the selected model against held-out data. Reversing the definition of error reverses the correction. The fitted offset is a hypothesis, never a controller instruction.

## Split by original demonstration

`python scripts/engineer.py split GROUPS`

Use a string `seed`, integer `holdout_count` and an array `views`. Each view specifies a unique `name`, positive `hz`, `gripper` as `open_to_closed`, `closed_to_open` or `not_applicable`, and `sources` mapping local episode IDs to the original demonstration IDs. Confirm timing and gripper semantics separately. The script checks supplied group identities. It cannot reconstruct a missing lineage.

## Compare suppliers

`python scripts/engineer.py compare CASE`

Declare the common `benchmark`, `baseline` ID, `mandatory` checks covering acceptance, hardware, interfaces, versions, safety, data and license, and `metrics` keyed by name. Each metric has explicit `worst`, `best` and positive `weight`. A lower best value models costs. List `options` with unique `id`, `kind` (reuse, configure, adapter, contribute or build), `version`, `evidence`, `benchmark`, `checks` and `values`. Checks are true, false or null. Unknown means untested. A build also requires `advantage_evidence`. Verify references yourself. A score cannot approve new development or rescue a failed requirement.
