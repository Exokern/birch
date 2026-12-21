"""Build a fixed-shape ONNX bundle from a reviewed local ACT checkpoint."""

import os
import sys
from contextlib import redirect_stdout
from importlib.metadata import version

import numpy as np

from .export import output_folder
from .inference import STATE, runner_for
from .robot_policy_deployment.scripts import edge
from .skill.scripts.project import append, require


def stats(processor, keys):
    require(
        all(getattr(mode, "value", mode) == "MEAN_STD" for mode in processor.norm_map.values()),
        "this exporter supports MEAN_STD only",
    )
    values = {}
    for key in keys:
        require(key in processor._tensor_stats, "missing normalization state")
        row = processor._tensor_stats[key]
        values[key] = {k: row[k].detach().cpu().tolist() for k in ("mean", "std")}
        values[key]["eps"] = processor.eps
        require(np.all(np.asarray(values[key]["std"]) >= 0), "invalid standard deviation")
    return values


def portable_model(message):
    """Remove exporter source locations, including nodes in nested ONNX graphs."""
    if hasattr(message, "doc_string"):
        message.ClearField("doc_string")
    if hasattr(message, "metadata_props"):
        props = message.metadata_props
        for i in reversed(range(len(props))):
            if props[i].key == "pkg.torch.onnx.stack_trace":
                del props[i]
    for field, value in message.ListFields():
        if field.message_type is None:
            continue
        if hasattr(value, "ListFields"):
            portable_model(value)
        else:
            for element in value:
                portable_model(element)


def check_features(c, cfg):
    inputs, targets = cfg["input_features"], cfg["output_features"]
    require(
        c["images"]
        and set(inputs) == {STATE, *c["images"]}
        and set(targets) == {"action"}
        and cfg["n_action_steps"] == c["steps"] <= cfg["chunk_size"]
        and cfg["n_obs_steps"] == 1
        and cfg.get("temporal_ensemble_coeff") is None,
        "match the fixed ACT input keys, single observation and execution horizon",
    )
    for role, spec in (("state", inputs[STATE]), ("action", targets["action"])):
        require(
            spec["type"] == role.upper() and spec["shape"] == [len(c[role]["names"])],
            f"check exported {role} width",
        )
    for name in c["images"]:
        shape = inputs[name]["shape"]
        require(
            inputs[name]["type"] == "VISUAL"
            and len(shape) == 3
            and shape[0] == 3
            and all(type(n) is int and 0 < n <= 8192 for n in shape),
            "expected fixed RGB input",
        )


def convert(checkpoint, mapping, output):
    report = edge.inspect(checkpoint)
    require(report["status"] == "layout_present", "check the ACT folder first")
    c = edge.read(mapping)
    edge.contract(c)
    cfg = edge.read(checkpoint / "config.json")
    check_features(c, cfg)
    for role, allowed in (
        (
            "pre",
            [
                "rename_observations_processor",
                "to_batch_processor",
                "device_processor",
                "normalizer_processor",
            ],
        ),
        ("post", ["unnormalizer_processor", "device_processor"]),
    ):
        rows = edge.read(checkpoint / f"policy_{role}processor.json")["steps"]
        require([r["registry_name"] for r in rows] == allowed, "unsupported ACT processor sequence")
        for p in rows:
            if "normalizer" in p["registry_name"]:
                require(
                    not p["config"].get("normalize_observation_keys")
                    and all(
                        p["config"]["norm_map"].get(k) == "MEAN_STD"
                        for k in (("ACTION",) if role == "post" else ("STATE", "VISUAL"))
                    ),
                    "this exporter requires complete MEAN_STD normalization",
                )
    for key in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
        os.environ[key] = "1"
    with output_folder(output) as stage, redirect_stdout(sys.stderr):
        try:
            import onnx
            import onnxscript  # noqa: F401
            import torch
        except ImportError as exc:
            raise ValueError(
                "install the learning and conversion extras with Python 3.12+"
            ) from exc
        stage.mkdir(mode=0o700)
        torch.set_num_threads(2)
        runner = runner_for(checkpoint.absolute(), c, "cpu")
        keys = [STATE, *runner.policy.config.image_features]
        names = ["state", *(f"rgb_{i}" for i in range(len(keys) - 1))]

        class Forward(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.network = runner.policy.model

            def forward(self, state, *images):
                result = self.network({STATE: state, "observation.images": list(images)})[0]
                return result[:, : c["steps"]]

        inputs = tuple(torch.zeros(1, *cfg["input_features"][key]["shape"]) for key in keys)
        model_path = stage / "model.onnx"
        torch.onnx.export(
            Forward().eval(),
            inputs,
            model_path,
            opset_version=18,
            dynamo=True,
            external_data=False,
            input_names=names,
            output_names=["prediction"],
        )
        graph = onnx.load(model_path, load_external_data=False)
        portable_model(graph)
        onnx.save(graph, model_path)
        del graph
        onnx.checker.check_model(str(model_path))
        require(set(stage.iterdir()) == {model_path}, "expected a self-contained model")
        doc = {
            "format": 1,
            "contract": c,
            "source_sha256": report["source_sha256"],
            "keys": keys,
            "names": names,
            "shapes": [list(i.shape) for i in inputs],
            "model_sha256": edge.digest(model_path),
            "normalize": stats(runner.preprocessor.steps[-1], keys),
            "restore": stats(runner.postprocessor.steps[0], ["action"])["action"],
            "versions": {k: version(k) for k in ("lerobot", "torch", "onnx", "onnxscript")},
        }
        require(
            edge.inspect(checkpoint)["source_sha256"] == report["source_sha256"],
            "checkpoint changed",
        )
        append(stage / "bundle.json", doc)
        digest = edge.digest(stage / "bundle.json")
    return {
        "artifact_sha256": digest,
        "source_sha256": doc["source_sha256"],
        "authority": "none",
        "status": "exported",
        "runtime": "unverified",
        "output": str(output),
    }
