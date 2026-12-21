"""Observation-only recording with an explicit review step and durable provenance."""

from __future__ import annotations

import re
import shutil
import threading
import time
import uuid
from collections import deque
from hashlib import sha256
from pathlib import Path

from filelock import FileLock, Timeout
from mcap.exceptions import McapError

from .skill.scripts import project
from .skill.scripts.engineer import read_json, require
from .streams import Capture, Profile, Sample, validate

EPISODES = "evidence/episodes"


def file_hash(path: Path):
    require(path.is_file() and not path.is_symlink(), "missing recording or unsafe link")
    before = path.stat()
    h = sha256()
    count = 0
    with path.open("rb") as fp:
        for block in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(block)
            count += len(block)
    after = path.stat()
    require(
        count == before.st_size == after.st_size
        and before.st_dev == after.st_dev
        and before.st_ino == after.st_ino
        and before.st_mtime_ns == after.st_mtime_ns
        and not path.is_symlink(),
        f"{path.name} was incomplete or changed during reading. Verify a complete local copy.",
    )
    return h.hexdigest()


def context(root):
    meta, events, head = project.read(root)
    record = project.status(root, meta, events)
    # Only compare technical facts. Logging trials must not invalidate earlier episodes.
    technical = {"facts": record["facts"], "goal": record["goal"]}
    return meta, events, head, sha256(project.encode(technical)).hexdigest()


def folder(root: Path, key: str):
    require(isinstance(key, str) and re.fullmatch("[0-9]{6,10}", key), "invalid episode ID")
    path = root / EPISODES / key
    require(
        not any(p.is_symlink() for p in (root / "evidence", root / EPISODES, path)),
        "episode links are disabled",
    )
    return path


def load_record(path: Path):
    require(not path.is_symlink(), "record link rejected")
    return read_json(path.read_bytes())


def evidence_index(events):
    return {e["trial"]["file"]: e["trial"]["sha256"] for e in events if "trial" in e}


def verified_take(root, key, *, index=None):
    path = folder(root, key)
    if index is None:
        index = evidence_index(project.read(root)[1])
    rel = f"{EPISODES}/{key}/decision.json"
    require(not (root / rel).is_symlink(), "decision link rejected")
    data = (root / rel).read_bytes()
    require(sha256(data).hexdigest() == index.get(rel), "decision not indexed or changed")
    record = read_json(data)
    require(record["id"] == key, "wrong recording")
    require(file_hash(path / "capture.mcap") == record["sha256"], "recording changed")
    return record, path / "capture.mcap"


def library(root: Path, *, check_file=file_hash):
    from .outcomes import resolve

    _, events, _, current = context(root)
    index = evidence_index(events)
    records = []
    for item in sorted((root / EPISODES).glob("*/decision.json"), reverse=True):
        key = item.parent.name
        directory = folder(root, key)
        try:
            rel = f"{EPISODES}/{key}/decision.json"
            require(project.digest(root, rel) == index.get(rel), "unindexed or changed decision")
            rec = load_record(directory / "decision.json")
            require(rec["id"] == key, "wrong recording")
            if rec.get("sha256"):
                require(
                    check_file(directory / "capture.mcap") == rec["sha256"], "recording changed"
                )
            review = load_record(directory / "review.json")
            require(all(rec[k] == v for k, v in review.items()), "review changed")
        except (OSError, ValueError, TypeError, KeyError):
            records.append({"id": key, "decision": "unverified", "excluded": ["integrity"]})
            continue
        require(rec["id"] == key, "inconsistent episode ID")
        records.append(
            dict(rec, context_changed=current != rec["context"], outcome=resolve(root, rec, index))
        )
    return records


class Station:
    def __init__(
        self,
        root: Path,
        profile: Profile,
        *,
        origin: str,
        source_id: str | None,
        source_window_ns=None,
        original_sha256=None,
        timing=None,
        diagnostic=False,
    ):
        self.root = root
        meta, _, _ = project.read(root)
        require(origin in ("simulation", "replay", "live"), "unknown source")
        require(
            profile.method.casefold() != "simulation" or origin == "simulation",
            "simulation needs a simulation project",
        )
        require(
            (origin == "simulation") == meta["demo"], "keep simulation and real projects separate"
        )
        require(origin == "live" or source_id, "replay requires the original source ID")
        if source_id is not None:
            require(
                isinstance(source_id, str)
                and 0 < len(source_id) <= 256
                and source_id.strip() == source_id,
                "invalid source identifier",
            )
        if source_window_ns is not None:
            require(
                source_id
                and isinstance(source_window_ns, list)
                and len(source_window_ns) == 2
                and all(type(x) is int for x in source_window_ns)
                and 0 <= source_window_ns[0] < source_window_ns[1] <= 2**63,
                "invalid source window",
            )
        self.source_window_ns = source_window_ns
        self.original_sha256 = original_sha256
        self.timing = timing
        self.source_diagnostic = diagnostic
        self.clock_reset = False
        self.last_seen = {}
        self.meta = meta
        self.profile = profile
        self.fields = profile.channels()
        self.origin = origin
        self.source_id = source_id
        self.guard = threading.RLock()
        self.state = "idle"
        self.review = None
        self.sink = None
        self.fault = None
        self.epoch = 0
        self.started = 0.0
        self.last_check = 0.0
        self.latest = {}
        self.last_arrival = {}
        self.windows = {k: deque(maxlen=max(30, int(v.hz * 2))) for k, v in self.fields.items()}
        self.points = deque(maxlen=400)
        self.owner = FileLock(str(root / ".recorder.lock"), thread_local=False)
        try:
            self.owner.acquire(timeout=0)
        except Timeout as exc:
            raise RuntimeError("another recorder owns this project") from exc
        try:
            folder(root, "000001").parent.mkdir(exist_ok=True)
            self.recover()
        except Exception:
            self.owner.release()
            raise

    def recover(self):
        for start in sorted((self.root / EPISODES).glob("*/start.json")):
            directory = folder(self.root, start.parent.name)
            if (directory / "decision.json").exists():
                continue
            report = directory / "review.json"
            if not report.exists():
                self._assess(directory, interrupted=True)
            self.review = load_record(report)
            require(
                Profile.model_validate(self.review["profile"]) == self.profile
                and self.review["origin"] == self.origin,
                f"pending episode {directory.name} needs its original profile and source type before switching",
            )
            self.state = "review"
            break

    def _assess(self, directory, interrupted=False):
        record = load_record(directory / "start.json")
        path = directory / "capture.mcap"
        try:
            profile = Profile.model_validate(record["profile"])
            from .timing import file_audit

            audit = file_audit(path, profile)
        except (OSError, ValueError, KeyError, McapError, EOFError, IndexError, TypeError) as exc:
            audit = {
                "eligible": False,
                "blockers": ["incomplete_capture"],
                "warnings": [],
                "streams": {},
                "duration_s": 0,
                "sync_ms": None,
                "close_times_s": [],
                "error": type(exc).__name__,
            }
        if interrupted:
            audit["eligible"] = False
            audit["blockers"].append("interrupted")
        report = dict(record, audit=audit, sha256=file_hash(path) if path.exists() else None)
        project.append(directory / "review.json", report)
        return report

    def library(self):
        return library(self.root)

    def free(self):
        return shutil.disk_usage(self.root).free

    def fresh(self, key):
        return key in self.last_arrival and time.monotonic() - self.last_arrival[key] <= max(
            0.75, 3 / self.fields[key].hz
        )

    def preflight(self):
        from .timing import live

        with self.guard:
            return live(self)

    def start(self, *, diagnostic=False):
        with self.guard:
            require(self.state == "idle", "finish the current episode first")
            require(not self.fault, "source fault")
            if self.origin == "live":
                require(self.fresh("state"), "waiting for fresh state measurements")
                require(
                    diagnostic or not self.preflight()["pilot_only"],
                    "preflight incomplete, choose a diagnostic pilot or resolve the timing and signal checks",
                )
            require(
                self.free() > self.profile.reserve_mb * 1_000_000 + 1024 * 1024,
                "storage reserve reached",
            )
            meta, events, _, fingerprint = context(self.root)
            existing = [int(d.name) for d in (self.root / EPISODES).iterdir() if d.name.isdecimal()]
            key = f"{max(existing, default=0) + 1:06d}"
            directory = folder(self.root, key)
            directory.mkdir(mode=0o700)
            self.current = key
            record = {
                "schema": 1,
                "project": meta["project"],
                "id": key,
                "started": project.now(),
                "profile": self.profile.model_dump(),
                "origin": self.origin,
                "source_id": self.source_id or uuid.uuid4().hex,
                "source_window_ns": self.source_window_ns,
                "original_sha256": self.original_sha256,
                "diagnostic": bool(diagnostic or self.source_diagnostic),
                "context": fingerprint,
                "project_revision": len(events),
            }
            project.append(directory / "start.json", record)
            self.diagnostic_mode = record["diagnostic"]
            lineage = {
                k: record[k]
                for k in (
                    "source_id",
                    "origin",
                    "source_window_ns",
                    "original_sha256",
                    "diagnostic",
                )
            }
            self.sink = Capture(
                directory / "capture.mcap",
                self.profile,
                provenance=dict(lineage, timing=self.timing),
            )
            self.started = self.last_check = time.monotonic()
            self.state = "recording"
            self.epoch += 1
            self.latest.clear()
            self.last_arrival.clear()
            for times in self.windows.values():
                times.clear()
            self.points.clear()
            return key

    def ingest(self, sample: Sample, *, epoch=None):
        with self.guard:
            if self.state in {"closed", "review", "fault"} or (
                epoch is not None and epoch != self.epoch
            ):
                return
            validate(sample, self.fields, decode=False)
            if self.origin == "live":
                if sample.t_ns < self.last_seen.get(sample.stream, -1):
                    self.clock_reset = True
                    if self.state == "recording" and not self.diagnostic_mode:
                        self.stop(interrupted=True)
                        return
                self.last_seen[sample.stream] = sample.t_ns
            if self.source_window_ns is not None:
                require(
                    self.source_window_ns[0] <= sample.t_ns < self.source_window_ns[1],
                    "sample outside source window",
                )
            now = time.monotonic()
            self.last_arrival[sample.stream] = now
            self.latest[sample.stream] = sample
            times = self.windows[sample.stream]
            if times and times[-1] >= sample.t_ns:
                times.clear()
                if sample.stream == "state":
                    self.points.clear()
            times.append(sample.t_ns)
            if sample.stream == "state":
                self.points.append((sample.t_ns, sample.data))
            if self.state == "recording":
                self.sink.append(sample)
                if now - self.last_check > 0.25:
                    self.watchdog()

    def watchdog(self):
        with self.guard:
            if self.state != "recording":
                return
            self.last_check = time.monotonic()
            if (
                self.free() < self.profile.reserve_mb * 1_000_000
                or self.last_check - self.started >= self.profile.limit_s
            ):
                self.stop(interrupted=True)

    def stop(self, interrupted=False):
        with self.guard:
            require(self.state == "recording", "nothing recording")
            self.epoch += 1
            try:
                self.sink.close()
            except OSError:
                interrupted = True
                self.fault = "write_failed"
            finally:
                self.sink = None
            try:
                self.review = self._assess(folder(self.root, self.current), interrupted)
            except Exception:
                self.state = "fault"
                self.fault = "review_failed"
                raise
            self.state = "review"
            return self.review

    def decide(self, key, decision, tags, note):
        with self.guard:
            require(
                self.state == "review" and self.review and key == self.review["id"],
                "review ID changed",
            )
            require(decision in ("keep", "failed", "discard"), "invalid decision")
            require(isinstance(note, str) and len(note) <= 1000, "invalid note")
            coverage = self.review["profile"]["coverage"]
            require(
                isinstance(tags, dict)
                and all(k in coverage and v in coverage[k] for k, v in tags.items()),
                "unknown coverage label",
            )
            fixed = self.review["profile"].get("reference_tags", {})
            require(
                all(tags.get(k, v) == v for k, v in fixed.items()), "cannot relabel known input"
            )
            tags = {**fixed, **tags}
            directory = folder(self.root, key)
            raw = directory / "capture.mcap"
            require(
                self.review["sha256"] == (file_hash(raw) if raw.exists() else None),
                "capture changed since review",
            )
            accepted = decision == "keep" and self.review["audit"]["eligible"]
            pending = bool(self.profile.criterion) or self.profile.action_kind == "derived"
            # Only a project-wide audit knows about changed context and duplicate sources.
            result = dict(
                self.review,
                decision=decision,
                tags=tags,
                note=note,
                signals_accepted=accepted,
                exportable=None if accepted and not pending else False,
            )
            project.append(directory / "decision.json", result)
            self.review = None
            self.state = "idle"
            if self.origin == "live":
                self.last_arrival.clear()
                self.latest.clear()
                self.points.clear()
                for times in self.windows.values():
                    times.clear()
            try:
                self._index(result)
            except (ValueError, OSError) as exc:
                # The saved decision survives even if an independent project writer won the race.
                self.fault = f"saved_but_index_pending: {exc}"
            self.recover()
            return result

    def _index(self, result):
        meta, events, last = project.read(self.root)
        summary = result["audit"]
        key = result["id"]
        basis = {"simulation": "simulation", "replay": "calculation", "live": "observation"}[
            result["origin"]
        ]
        trial = {
            "goal": result["profile"]["task"],
            "basis": basis,
            "result": f"Episode {key} · {result['decision']} · {summary['duration_s']} s · {summary['blockers']}",
            "file": f"{EPISODES}/{key}/decision.json",
            "depends_on": sorted(
                {k for e in events[: result["project_revision"]] for k in e.get("changes", {})}
            ),
        }
        add_trial(self.root, meta, events, last, trial)

    def close(self):
        with self.guard:
            if self.state == "closed":
                return
            try:
                if self.state == "recording":
                    self.stop(interrupted=True)
            finally:
                self.state = "closed"
                self.owner.release()


def add_trial(root, meta, events, last, trial, *, expected_hash=None):
    event = project.updated(
        root,
        {"project": meta["project"], "base": len(events), "demo": meta["demo"], "trial": trial},
        meta,
        len(events),
    )
    if expected_hash is not None:
        require(event["trial"]["sha256"] == expected_hash, "measurement changed while reading")
    project.append(
        root / "history" / f"{len(events) + 1:08d}.json",
        {"previous": last, "event": event, "digest": sha256(project.encode(event)).hexdigest()},
    )
