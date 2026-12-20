"""A saved take is evidence of signal collection. Bind process results separately."""

import operator
from hashlib import sha256
from typing import Annotated

from pydantic import StringConstraints

from .skill.scripts import project
from .skill.scripts.engineer import read_json, require
from .station import EPISODES, add_trial, context, verified_take
from .streams import Contract, Criterion, Name


class Measurement(Contract):
    episode: Name
    capture_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    observed_by: Name
    signal: Name
    unit: Name
    value: float


def evidence_path(key):
    return f"evidence/outcomes/{key}.json"


def criterion_met(rule, value):
    predicates = {
        "lt": operator.lt,
        "le": operator.le,
        "eq": operator.eq,
        "gt": operator.gt,
        "ge": operator.ge,
    }
    return type(value) in (float, int) and predicates[rule.op](value, rule.target)


def inspect(root, rec, digest):
    rel = evidence_path(rec["id"])
    require(project.digest(root, rel) == digest, "outcome file changed")
    require((root / rel).stat().st_size <= 16384, "expected one independent measurement")
    data = (root / rel).read_bytes()
    require(sha256(data).hexdigest() == digest, "measurement changed during review")
    rule = Criterion.model_validate(rec["profile"]["criterion"])
    result = Measurement.model_validate(read_json(data))
    require(
        result.episode == rec["id"] and result.capture_sha256 == rec["sha256"], "wrong recording"
    )
    require(
        result.signal == rule.signal and result.unit == rule.unit,
        "unexpected outcome signal or unit",
    )
    met = criterion_met(rule, result.value)
    return {
        "status": "met" if met else "failed",
        "value": result.value,
        "signal": rule.signal,
        "unit": rule.unit,
        "op": rule.op,
        "target": rule.target,
        "sha256": digest,
        "file": rel,
        "basis": "reported measurement",
        "authority": "none",
    }


def resolve(root, rec, index):
    if not rec["profile"].get("criterion"):
        return None
    rel = evidence_path(rec["id"])
    if rel not in index:
        return {"status": "pending", "file": rel}
    try:
        return inspect(root, rec, index[rel])
    except (OSError, ValueError, KeyError, TypeError):
        return {"status": "changed", "file": rel}


def assess(root, key):
    meta, events, last, current = context(root)
    rec, _ = verified_take(root, key)
    require(rec["profile"].get("criterion"), "profile has no independent outcome criterion")
    require(
        rec["context"] == current and rec["project"] == meta["project"], "project context changed"
    )
    index = {e["trial"]["file"]: e["trial"]["sha256"] for e in events if "trial" in e}
    decision = f"{EPISODES}/{key}/decision.json"
    require(
        index.get(decision) == project.digest(root, decision),
        "episode not indexed or decision changed",
    )
    rel = evidence_path(key)
    require(rel not in index, "outcome already registered")
    digest = project.digest(root, rel)
    result = inspect(root, rec, digest)
    statement = f"{result['signal']} · {result['value']} {result['unit']} · {result['status']}"
    trial = {
        "goal": f"{rec['profile']['task']} · {key}",
        "file": rel,
        "basis": "simulation" if meta["demo"] else "observation",
        "result": statement,
        "uncertainty": "Signal independence and measurement attribution require external review.",
        "depends_on": sorted({k for e in events for k in e.get("changes", {})}),
    }
    add_trial(root, meta, events, last, trial, expected_hash=digest)
    return result
