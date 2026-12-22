"""Observe native MuJoCo positions without changing the model, state or step function."""

import math


class JointTrace:
    """Observe each integration step. Set steps=None for event-terminated runs."""

    def __init__(self, model, data, *, steps):
        from mujoco import mjtJoint

        if getattr(data, "model", model) is not model or len(data.qpos) != model.nq:
            raise ValueError("expected data belonging to this model")
        self.dt = float(model.opt.timestep)
        if steps is not None and (type(steps) is not int or steps < 1):
            raise ValueError("expected a positive step count or None")
        if not math.isfinite(self.dt) or self.dt <= 0:
            raise ValueError("expected a positive timestep")
        self.data = data
        self.steps = steps
        self.previous = None
        self.regular = True
        self.samples = 0
        self.without_range = []
        self.unsupported = []
        self.joints = []
        self.events = {}
        self._roots = {}
        self._unsupported_ids = set()
        for j, raw_kind in enumerate(model.jnt_type):
            # NumPy scalars and binding enums can compare asymmetrically.
            kind = mjtJoint(int(raw_kind))
            name = model.joint(j).name or f"joint[{j}]"
            if kind == mjtJoint.mjJNT_FREE:
                continue
            # Keep passive joints and grippers under the same kinematic root.
            root = int(model.body_rootid[model.jnt_bodyid[j]])
            self._roots.setdefault(root, []).append(j)
            if not model.jnt_limited[j]:
                self.without_range.append(name)
                continue
            low, high = map(float, model.jnt_range[j])
            if (
                kind not in (mjtJoint.mjJNT_SLIDE, mjtJoint.mjJNT_HINGE)
                or not -math.inf < low < high < math.inf
            ):
                self.unsupported.append(name)
                self._unsupported_ids.add(j)
                continue
            unit = "rad" if kind == mjtJoint.mjJNT_HINGE else "model_length"
            self.joints.append((j, int(model.jnt_qposadr[j]), name, unit, low, high))
        self.observe()

    def observe(self):
        now = float(self.data.time)
        if not math.isfinite(now):
            raise ValueError("invalid simulation time")
        if self.previous is not None:
            self.regular &= math.isclose(now - self.previous, self.dt, rel_tol=1e-6)
        self.previous = now
        qpos = self.data.qpos
        for j, index, name, unit, low, high in self.joints:
            q = float(qpos[index])
            if not math.isfinite(q):
                raise ValueError("non-finite joint position")
            amount = max(low - q, q - high)
            if amount <= 0:
                continue
            if j not in self.events:
                self.events[j] = {
                    "name": name,
                    "joint_id": j,
                    "unit": unit,
                    "limits": [low, high],
                    "first_sample": self.samples,
                    "samples": 0,
                    "peak": 0.0,
                }
            event = self.events[j]
            event["samples"] += 1
            if amount > event["peak"]:
                event.update(peak=amount, position_at_peak=q, peak_sample=self.samples)
        self.samples += 1

    def report(self, *, executed_steps=None):
        """For variable horizons, supply the simulator's independent step count."""
        if executed_steps is not None:
            if self.steps is not None:
                raise ValueError("a fixed step count cannot be overridden")
            if type(executed_steps) is not int or executed_steps < 1:
                raise ValueError("expected a positive executed step count")
        steps = self.steps if self.steps is not None else executed_steps
        expected = steps + 1 if steps is not None else None
        complete = (
            self.regular and self.samples == expected and float(self.data.time) == self.previous
        )
        checked = {joint[0] for joint in self.joints}

        def status(ids):
            if any(j in self.events for j in ids):
                return "outside"
            if (
                complete
                and any(j in checked for j in ids)
                and self._unsupported_ids.isdisjoint(ids)
            ):
                return "within_declared"
            return "unverified"

        return {
            "status": status(checked | self._unsupported_ids),
            "complete": complete,
            "samples": self.samples,
            "expected_samples": expected,
            "timestep_s": self.dt,
            "checked": [j[2] for j in self.joints],
            "without_range": list(self.without_range),
            "unsupported": list(self.unsupported),
            "excursions": [dict(e, limits=list(e["limits"])) for e in self.events.values()],
            "roots": [
                {
                    "body_id": root,
                    "joint_ids": list(ids),
                    "checked_ids": [j for j in ids if j in checked],
                    "status": status(ids),
                }
                for root, ids in self._roots.items()
            ],
        }
