# Vendor-neutral engineering decisions

**Use the best. Connect what exists. Build what's missing.**

## Decide on evidence

1. **Acceptance.** State the user-visible outcome, a failure that could appear successful, hard limits and an independent test. Specify the current solution even when it is manual work.
2. **Discovery.** Search current vendor support, commercial offerings, maintained open implementations and approved specialist skills. Check beyond [the source shortlist](sources.md). Look for changes since the last decision. Preserve query, search date, candidate revision and reason for excluding close alternatives.
3. **Compatibility.** Screen for hardware variant, licenses and use rights, interfaces, version matrix, safety constraints, data location, support and cost ceiling. A missing capability differs from missing access. An unknown hard check prevents selection. Rejecting one version leaves other versions open.
4. **Controlled comparison.** Freeze representative and adverse cases, inputs, metric direction, cost horizon, time budget, stop rules and weights before seeing outcomes. Measure task quality, reliability, setup time, operating cost and maintenance in appropriate units. Run a small function test before a broad benchmark. Do not infer quality from popularity or model size.
5. **Choice.** Use an existing solution when it meets the constraints. Next test configuration, composition, a narrow adapter or upstream contribution. Include integration and ongoing maintenance in all estimates. A tie needs a discriminating test. If no tested solution passes, state what remains open.
6. **Reassessment.** Preserve the test and versions. Re-evaluate on firmware or requirement changes, stronger alternatives or degraded performance. Retire a local adapter if maintained upstream support meets the same requirements.

Use [the comparison script](checks.md) for explicit, comparable inputs. Never invent scores or mandatory passes to produce a ranking. Repeat with organization identifiers exchanged while keeping support, costs and results unchanged. Investigate any change in technical choice.

## Assess a gap

Write a short internal evidence record with the precise task, best tested candidate and revision, smallest reproducible exception, expected and observed outcomes, independent countercheck, user impact, smallest remedy, effort, maintenance, reuse potential and the result that would eliminate the gap. Keep customer evidence local. Do not submit an issue or contact a supplier without authorization.

| Possible investment | Use or integrate first | Evidence needed to justify more |
| --- | --- | --- |
| Driver directory | Vendor SDK, ROS Index, existing catalogs | A specific hardware, tool and firmware combination cannot be identified reliably |
| Capability description | Native metadata and Robot Skill Spec | A required test result is lost across systems |
| Failure Atlas | Vendor diagnosis, matched reports and a diagnostic harness | Repeated misdiagnosis prevented by a tested counterexample |
| Robot Check | Snapshot diff, requirements validation and explicit bindings | A working remap and a broken mapping remain indistinguishable at the capability level |
| VLA Arena | Existing evaluation frameworks and held-out cases | A missing industrial criterion changes the ranking |
| Reliability challenge | Existing signals, acceptance tests and statistics | A documented blind spot requires a different experiment or sample design |
| Skill Store | Internal libraries, package indexes and model hubs | A reusable proof is repeatedly unavailable at a transfer boundary |
| EXOKERN Runtime | Vendor runtimes, ROS 2, deployment and inference engines | A measured bottleneck or failure mode survives supported configuration and composition |

A customer-specific patch can be justified by a single case. An investment decision needs a separate comparison of value, reuse, risk and ownership. Never grant EXOKERN priority in that comparison.
