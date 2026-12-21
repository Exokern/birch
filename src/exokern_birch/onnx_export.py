"""Build a fixed-shape ONNX bundle from a reviewed local ACT checkpoint."""

import os
import sys
from contextlib import redirect_stdout
from importlib.metadata import version
from pathlib import Path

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


def write_cpu_entry(stage):
    """Bundle the same checked CPU runner used by infer-onnx. Only digests enter source."""
    scripts = Path(edge.__file__).parent
    for name in ("LICENSE.txt", "NOTICE.txt"):
        (stage / name).write_bytes((scripts.parent / name).read_bytes())
    for name in ("edge.py", "edge_runtime.py"):
        (stage / name).write_bytes((scripts / name).read_bytes())
    digests = {
        key: edge.digest(stage / key) for key in ("bundle.json", "edge.py", "edge_runtime.py")
    }
    template = (scripts / "deploy.py").read_text(encoding="utf-8")
    require(template.count("APPROVED = {}") == 1, "missing CPU entry template")
    entry = stage / "deploy.py"
    entry.write_text(template.replace("APPROVED = {}", f"APPROVED = {digests!r}"), encoding="utf-8")
    return edge.digest(entry)


def compact_tokens(program):
    """Avoid exporting a Slice, Squeeze and Unsqueeze for every ACT image token.

    A full ordered unbind on axis zero followed by a stack on that axis restores
    the tensor. Keep the other tokens in order. Leave all partial runs alone.
    """
    import operator
    from itertools import groupby

    import torch

    aten = torch.ops.aten
    graph = program.graph_module.graph

    def source(item):
        if item.target is operator.getitem:
            parent = item.args[0]
            if (
                isinstance(parent, torch.fx.Node)
                and parent.target is aten.unbind.int
                and len(parent.args) == 1
                and not parent.kwargs
            ):
                return parent
        return None

    def segments(items):
        groups = []
        for unpack, run in groupby(items, source):
            rows = list(run)
            if unpack is None:
                groups.append(rows)
                continue
            tensor = unpack.args[0]
            shape = tensor.meta["val"].shape
            if (
                len(shape) != 3
                or type(shape[0]) is not int
                or shape[0] != len(rows)
                or any(row.args[1] != i for i, row in enumerate(rows))
            ):
                return []
            groups.append(tensor)
        return groups

    changes = 0
    for node in list(graph.nodes):
        if node.target is not aten.stack.default or len(node.args) != 1 or node.kwargs:
            continue
        groups = segments(node.args[0])
        if not any(isinstance(g, torch.fx.Node) for g in groups):
            continue
        with graph.inserting_before(node):
            inputs = []
            for group in groups:
                if isinstance(group, list):
                    prefix = graph.call_function(aten.stack.default, (group,))
                    prefix.meta["val"] = node.meta["val"][: len(group)]
                    inputs.append(prefix)
                else:
                    inputs.append(group)
        node.target = aten.cat.default
        node.args = (inputs,)
        changes += 1
    if changes:
        graph.eliminate_dead_code()
        graph.lint()
        program.graph_module.recompile()
        program.validate()
    return changes


def convert(checkpoint, mapping, output, *, standalone=False, optimization="default"):
    require(optimization in ("default", "disabled"), "invalid runtime optimization")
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
        # The bare input name "state" is reserved by the Core ML program parser.
        names = ["robot_state", *(f"rgb_{i}" for i in range(len(keys) - 1))]

        class Forward(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.network = runner.policy.model

            def forward(self, state, *images):
                result = self.network({STATE: state, "observation.images": list(images)})[0]
                return result[:, : c["steps"]]

        inputs = tuple(torch.zeros(1, *cfg["input_features"][key]["shape"]) for key in keys)
        model_path = stage / "model.onnx"
        program = torch.export.export(Forward().eval(), inputs, strict=False)
        compact_tokens(program)
        torch.onnx.export(
            program,
            inputs,
            model_path,
            opset_version=18,
            dynamo=True,
            optimize=True,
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
        if optimization != "default":
            doc["runtime_optimization"] = optimization
        append(stage / "bundle.json", doc)
        digest = edge.digest(stage / "bundle.json")
        entry = {"deploy_sha256": write_cpu_entry(stage)} if standalone else {}
    return {
        **entry,
        "artifact_sha256": digest,
        "source_sha256": doc["source_sha256"],
        "authority": "none",
        "status": "exported",
        "runtime": "unverified",
        "output": str(output),
    }
