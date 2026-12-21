"""Review local compute, optional read-only account probes and bounded cost estimates."""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal, localcontext
from pathlib import Path

PROVIDERS = {
    "runpod": (
        ["runpodctl", "user", "--output", "json"],
        "https://docs.runpod.io/runpodctl/overview",
    ),
    "brev": (["brev", "ls", "--json"], "https://docs.nvidia.com/brev/latest/cli/getting-started"),
    "hf-jobs": (
        ["hf", "auth", "whoami", "--json"],
        "https://huggingface.co/docs/hub/en/jobs-configuration",
    ),
}
MONEY = {"budget", "hourly_per_gpu", "host_per_hour", "storage_max", "transfer_max", "other_max"}
COUNTS = {"increment_minutes", "max_minutes", "gpu_count"}
FIELDS = COUNTS | MONEY | {"valid_until", "provider", "gpu", "currency", "region"}


def require(valid, message):
    if not valid:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj), "repeated quote field")
    return obj


def access(key, probe):
    command, url = PROVIDERS[key]
    path = shutil.which(command[0])
    state = {
        "client": command[0],
        "installed": bool(path),
        "status": "unverified" if path else "cli_missing",
        "quota": "unverified",
        "setup": url,
        "attempted": False,
    }
    if not path or not probe:
        return state
    # Only built-in read operations. Never return provider output, balances or identity.
    state["attempted"] = True
    try:
        result = subprocess.run(
            [path, *command[1:]],
            stdin=subprocess.DEVNULL,
            timeout=15,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
            env={**os.environ, "NO_COLOR": "1", "HF_HUB_DISABLE_TELEMETRY": "1"},
        )
        if result.returncode:
            text = (result.stdout + result.stderr).lower()
            if any(
                s in text
                for s in (
                    "not configured",
                    "not logged in",
                    "no api key",
                    "login required",
                    "no token found",
                )
            ):
                state["status"] = "login_required"
            elif any(
                s in text for s in ("401", "403", "unauthorized", "permission denied", "forbidden")
            ):
                state["status"] = "permission_unverified"
            return state
        obj = json.loads(result.stdout)
        if isinstance(obj, dict) and (obj.get("error") or obj.get("errors")):
            return state
        if (
            key == "runpod"
            and isinstance(obj, dict)
            and obj.get("id")
            or key == "hf-jobs"
            and isinstance(obj, dict)
            and obj.get("name")
            or key == "brev"
            and isinstance(obj, list)
        ):
            state["status"] = "read_access"
    except (OSError, subprocess.TimeoutExpired, ValueError, RecursionError):
        pass
    return state


def estimate(q):
    """Estimate a single offer for an agreed interval, rounding cost upward to cents."""
    require(isinstance(q, dict) and not q.keys() - FIELDS, "unknown quote fields")
    missing = sorted(k for k in FIELDS if q.get(k) is None)
    if missing:
        return {"status": "incomplete", "missing": missing}
    require(
        q["provider"] in PROVIDERS
        and all(isinstance(q[k], str) and q[k].strip() for k in ("gpu", "region")),
        "specify the provider, region and GPU",
    )
    require(
        isinstance(q["currency"], str) and re.fullmatch("[A-Z]{3}", q["currency"]),
        "use one currency code",
    )
    require(
        all(type(q[k]) is int and 0 < q[k] <= 10**7 for k in COUNTS),
        "invalid quote duration or count",
    )
    require(
        all(
            isinstance(q[k], str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,10})?", q[k])
            for k in MONEY
        ),
        "use nonnegative decimal strings for prices and budget",
    )
    require(isinstance(q["valid_until"], str), "include a quote expiry")
    when = datetime.fromisoformat(q["valid_until"])
    require(when.tzinfo is not None, "include the quote timezone")
    unit = q["increment_minutes"]
    billed = ((q["max_minutes"] + unit - 1) // unit) * unit
    costs = {k: Decimal(q[k]) for k in MONEY}
    with localcontext() as ctx:
        ctx.prec = 50
        rate = costs["hourly_per_gpu"] * q["gpu_count"] + costs["host_per_hour"]
        total = (
            rate * billed / 60 + costs["storage_max"] + costs["transfer_max"] + costs["other_max"]
        )
        high = total.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    state = (
        "expired"
        if when <= datetime.now(UTC)
        else ("over_budget" if high > costs["budget"] else "within_estimate")
    )
    return {
        "provider": q["provider"],
        "gpu": q["gpu"],
        "region": q["region"],
        "estimate": str(high),
        "budget": q["budget"],
        "billed_minutes": billed,
        "currency": q["currency"],
        "status": state,
        "valid_until": q["valid_until"],
        "scope": "Supplied rates only. No reservation, approval or enforced spending cap.",
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--probe",
        choices=tuple(PROVIDERS),
        help="contact one provider with its installed CLI for a read-only check",
    )
    cli.add_argument("--quote", type=Path, help="local cost assumptions, no provider lookup")
    args = cli.parse_args()
    try:
        result = {
            "authority": "none",
            "job_submitted": False,
            "upload": False,
            "required": [
                "account",
                "quota",
                "region",
                "transfer_approval",
                "artifact_rights",
                "budget",
                "time_limit",
                "checkpoint_recovery",
                "shutdown",
                "retention",
                "explicit_approval",
            ],
            "providers": {
                "local": {
                    "os": platform.system(),
                    "arch": platform.machine(),
                    "cpu_count": os.cpu_count(),
                    "gpu": "unverified",
                    "free_bytes": shutil.disk_usage(Path.cwd()).free,
                }
            },
        }
        if args.quote:
            q = json.loads(args.quote.read_bytes(), object_pairs_hook=unique)
            result["quote"] = estimate(q)
            require(
                not args.probe or q.get("provider") == args.probe, "probe and quote provider differ"
            )
        result["providers"].update({key: access(key, key == args.probe) for key in PROVIDERS})
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
