"""Ground structured requests in a local snapshot. Results have no execution authority."""

import argparse
import hashlib
import json
import math
import re
import runpy
import unicodedata
from pathlib import Path

if __package__:
    from .project import read_json, require
else:
    helpers = runpy.run_path(str(Path(__file__).with_name("project.py")))
    read_json, require = helpers["read_json"], helpers["require"]

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def name(x):
    return (
        isinstance(x, str) and bool(x.strip()) and len(x) <= 180 and all(c.isprintable() for c in x)
    )


def slug(x):
    return name(x) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", x)


def label(s):
    return unicodedata.normalize("NFC", " ".join(s.casefold().split()))


def duration(x):
    return type(x) in (int, float) and math.isfinite(x) and x >= 0


def validate(req, scene):
    require(
        set(req) == {"action", "roles"}
        and slug(req["action"])
        and isinstance(req["roles"], dict)
        and all(slug(k) and name(v) for k, v in req["roles"].items()),
        "provide a structured action and its named roles",
    )
    require(
        set(scene)
        == {"id", "basis", "entities", "capabilities", "now_ns", "max_age_ms", "clock_error_ms"}
        and slug(scene["id"])
        and scene["basis"] in ("fixture", "recording", "simulation"),
        "use an identified offline snapshot",
    )
    require(
        type(scene["now_ns"]) is int
        and scene["now_ns"] >= 0
        and duration(scene["max_age_ms"])
        and (scene["clock_error_ms"] is None or duration(scene["clock_error_ms"])),
        "provide a common time and a nonnegative age budget",
    )
    require(
        isinstance(scene["capabilities"], dict) and isinstance(scene["entities"], list),
        "invalid scene",
    )
    for action, roles in scene["capabilities"].items():
        require(
            slug(action)
            and isinstance(roles, dict)
            and roles
            and all(slug(k) and slug(v) for k, v in roles.items()),
            "declare the expected role types",
        )
    ids = set()
    for entity in scene["entities"]:
        require(
            set(entity) - {"at"} == {"id", "names", "kind", "ns"}
            and slug(entity["id"])
            and slug(entity["kind"])
            and label(entity["id"]) not in ids
            and isinstance(entity["names"], list)
            and all(map(name, entity["names"]))
            and ("at" not in entity or slug(entity["at"]))
            and type(entity["ns"]) is int
            and entity["ns"] >= 0,
            "invalid or repeated entity",
        )
        ids.add(label(entity["id"]))


def current(entity, scene):
    bound = scene["clock_error_ms"]
    if bound is None or (bound == 0 and scene["basis"] == "recording"):
        return False
    age = (scene["now_ns"] - entity["ns"]) / 1e6
    return age >= -bound and age + bound <= scene["max_age_ms"]


def at_source(hits, scene, source, kind):
    """Only eliminate a namesake when its different, current location is known."""
    places = {e["id"]: e for e in scene["entities"] if e["kind"] == kind}
    for item in hits:
        location = places.get(item.get("at"))
        if location is None or not current(item, scene) or not current(location, scene):
            return hits
    match = [e for e in hits if e["at"] == source]
    return match if len(match) == 1 else hits


def preview(req, scene):
    validate(req, scene)
    action = req["action"]
    roles = req["roles"]
    needs = scene["capabilities"].get(action)
    candidates = {}
    resolved = {}
    issues = []
    if not needs:
        issues.append("unregistered_action")
    else:
        bound = scene["clock_error_ms"]
        if bound is None or (bound == 0 and scene["basis"] == "recording"):
            issues.append("clock_unverified")
        for role in sorted(roles.keys() - needs.keys()):
            issues.append("unexpected_" + role)
        # A named source may constrain the object even if object comes first in the file.
        for role in sorted(needs, key=lambda k: k != "source"):
            kind = needs[role]
            if role not in roles:
                issues.append("missing_" + role)
                continue
            query = label(roles[role])
            hits = [
                e
                for e in scene["entities"]
                if kind == e["kind"] and query in {label(v) for v in [e["id"], *e["names"]]}
            ]
            candidates[role] = sorted(e["id"] for e in hits)
            if (
                role == "object"
                and len(hits) > 1
                and not any(label(item["id"]) == query for item in hits)
                and "source" in resolved
                and "time_source" not in issues
                and "clock_unverified" not in issues
            ):
                hits = at_source(hits, scene, resolved["source"], needs["source"])
            if len(hits) != 1:
                issues.append(("ambiguous_" if hits else "unknown_") + role)
                continue
            item = hits[0]
            resolved[role] = item["id"]
            if "clock_unverified" not in issues and not current(item, scene):
                issues.append("time_" + role)
        if "object" in resolved and "source" in resolved:
            obj = next(e for e in scene["entities"] if e["id"] == resolved["object"])
            if obj.get("at") != resolved["source"]:
                issues.append("source_relation_unconfirmed")
    return {
        "action": action,
        "basis": scene["basis"],
        "scene": scene["id"],
        "status": "clarify" if issues else "preview",
        "issues": issues,
        "resolved": resolved,
        "candidates": candidates,
        "authority": "none",
        "sent": False,
        "scope": "Recorded names, relations and time only. No perception, planning, authorization or commands.",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("request", "scene"):
        p.add_argument(key, type=Path, nargs="?")
    p.add_argument("--example", choices=["pick"], help="use the fixed synthetic pick request")
    p.add_argument(
        "--simulate",
        action="store_true",
        help="only the bundled example, requires the simulation extra",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="exit 3 if a request needs clarification or the simulated pick check failed",
    )
    args = p.parse_args()
    try:
        if args.example:
            require(not (args.request or args.scene), "choose the example or two files")
            files = [ASSETS / "pick.json", ASSETS / "scene.json"]
        else:
            require(
                args.request and args.scene and not args.simulate,
                "provide two files for preview, or --example pick to simulate",
            )
            files = [args.request, args.scene]
        raw = [p.read_bytes() for p in files]
        result = preview(*(read_json(b) for b in raw))
        result["sha256"] = {
            k: hashlib.sha256(b).hexdigest() for k, b in zip(("request", "scene"), raw, strict=True)
        }
        if args.simulate:
            require(
                result["status"] == "preview"
                and result["resolved"] == {"object": "sample", "source": "center"}
                and result["scene"] == "birch-scara-center"
                and result["basis"] == "simulation"
                and result["action"] == "pick",
                "unexpected example binding",
            )
            try:
                from exokern_birch import scara
            except ImportError as exc:
                raise ValueError(
                    "install the optional BIRCH companion with the simulation extra"
                ) from exc
            result["simulation"] = {
                "observed": scara.experiment(pick_only=True),
                "countercheck": scara.experiment(pick_only=True, intervention="miss"),
                "scope": "Fixed local MuJoCo pick up to lift only.",
            }
        print(json.dumps(result, allow_nan=False, indent=2))
        if args.strict and (
            result["status"] != "preview"
            or (
                args.simulate
                and (
                    not result["simulation"]["observed"]["held"]
                    or result["simulation"]["countercheck"]["held"]
                )
            )
        ):
            raise SystemExit(3)
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        AttributeError,
        IndexError,
        RecursionError,
        OverflowError,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
