"""Observe native MuJoCo positions without changing the model, state or step function."""

import math


class JointTrace:
    """Start at reset and call observe after each single integration step."""

    def __init__(self, model, data, *, steps):
        from mujoco import mjtJoint

        if getattr(data, "model", model) is not model or len(data.qpos) != model.nq:
            raise ValueError("expected data belonging to this model")
        self.dt = float(model.opt.timestep)
        if type(steps) is not int or steps < 1 or not math.isfinite(self.dt) or self.dt <= 0:
            raise ValueError("expected a positive step count and timestep")
        self.data = data
        self.steps = steps
        self.previous = None
        self.regular = True
        self.samples = 0
        self.without_range = []
        self.unsupported = []
        self.joints = []
        self.events = {}
        for j, raw_kind in enumerate(model.jnt_type):
            # NumPy scalars and binding enums can compare asymmetrically.
            kind = mjtJoint(int(raw_kind))
            name = model.joint(j).name or f"joint[{j}]"
            if kind == mjtJoint.mjJNT_FREE:
                continue
            if not model.jnt_limited[j]:
                self.without_range.append(name)
                continue
            low, high = map(float, model.jnt_range[j])
            if (
                kind not in (mjtJoint.mjJNT_SLIDE, mjtJoint.mjJNT_HINGE)
                or not -math.inf < low < high < math.inf
            ):
                self.unsupported.append(name)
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

    def report(self):
        complete = self.regular and self.samples == self.steps + 1
        status = "unverified"
        if self.events:
            status = "outside"
        elif complete and self.joints and not self.unsupported:
            status = "within_declared"
        return {
            "status": status,
            "complete": complete,
            "samples": self.samples,
            "expected_samples": self.steps + 1,
            "timestep_s": self.dt,
            "checked": [j[2] for j in self.joints],
            "without_range": list(self.without_range),
            "unsupported": list(self.unsupported),
            "excursions": [e.copy() for e in self.events.values()],
        }
