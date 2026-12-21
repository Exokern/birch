# Local and remote training

Start with a small experiment and measured memory, time, utilization and storage. Check data rights and whether smaller batches, gradient accumulation, a smaller baseline or a local server solve the problem. For a request involving NVIDIA, distinguish a local GPU, a remote provider such as Brev, a simulation package and an inference runtime.

## Identify access

Run `python -I scripts/compute.py` or `birch compute` on the authorized host. The default inventory is local. It reports installed CLI names for this environment, CPU count and available storage. GPU readiness and accounts stay unverified. A browser login or a connector on another host is separate.

When the user authorizes an account check, confirm the resolved client is the trusted provider binary. Run `birch compute --probe runpod`, `--probe brev` or `--probe hf-jobs` only for that provider. This invokes one account or list command and discards identifying output. It does not create a job.

| Provider | Read-only probe | If setup is missing |
| --- | --- | --- |
| [RunPod](https://docs.runpod.io/runpodctl/overview) | `runpodctl user --output json` | Ask the user to set up an account and configure the appropriate local profile. The official setup can also modify SSH keys. Review that separately |
| [NVIDIA Brev](https://docs.nvidia.com/brev/latest/guides/ai-agents/cli-with-agents) | `brev ls --json` | Check the CLI version and organization. The user authenticates locally with the provider flow. `brev login` can affect SSH setup |
| [Hugging Face Jobs](https://huggingface.co/docs/hub/en/jobs-configuration) | `hf auth whoami --json` | The user signs in locally using `hf auth login` and verifies Jobs permissions and billing for the intended account |

Never ask for tokens, payment details, SSH keys or passwords in chat. Do not run a setup wizard with account or SSH side effects unless that exact action was authorized. Missing software, missing login, access denied, inconclusive response and available quota are separate findings.

## Bound the experiment

1. Check current provider availability and pricing for the required region and accelerator. Include startup and saving time, billing increment, attached storage after shutdown, transfer, tax, retries and possible stop delays. Agree on an upper bound, approved input scope, deadline, retention, recovery and who owns shutdown.
2. Make a separate local copy of the [expired fictional offer](../assets/quote.json). Replace every assumption with the current offer and the user's budget. Use decimal strings, one currency with cent precision and an explicit time zone. Record any fixed minimum in the time or other-cost allowance. Run `birch compute --quote QUOTE.json`. The estimate rounds the duration to full billing increments and total upward. A CLI result never enforces a spending cap.
3. Check permissions, provider-side deadline, stop procedure, checkpoint retrieval and continued storage charges. For an installed HF CLI supporting `--dry-run`, an optional configuration check is `hf jobs run --dry-run --flavor l4x1 --timeout 5m python:3.13-slim python --version`. This tests argument resolution only. Keep the flag. It is not a quote or a training job.
4. If scope, access, an effective limit or approval is missing, return a local baseline and an exact list of gaps. The supplied command has no submission path. In a separately authorized training environment use the reviewed provider workflow, record the job ID privately, monitor costs, verify saved outputs and confirm shutdown and retained resources against the approved plan.
