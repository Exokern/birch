"""Command line for the project record, offline checks and local recorder."""

import argparse
import json
import secrets
import socket
import sys
import webbrowser
from importlib import metadata, util
from pathlib import Path

from .robot_check.scripts import robot_check
from .robot_policy_deployment.scripts import edge
from .robot_task_verification.scripts import verify_task
from .skill.scripts import catalog, choose, compute, engineer, integrate, lookup, project, request

PORTABLE = {
    "project": (project, "create, inspect or update a local robot project"),
    "check": (engineer, "offline engineering calculations"),
    "compute": (compute, "check local options, account access and supplied cost estimates"),
    "request": (request, "resolve a chat request against an offline snapshot"),
    "lookup": (lookup, "locate passages in local manuals or versioned public GitHub references"),
    "skills": (catalog, "find engineering skills and tasks or stage a skill for review"),
    "integrate": (
        integrate,
        "review, install and prove a pinned external tool in a new environment",
    ),
    "setup": (choose, "choose or recommend a project stack without installing it"),
    "robot-check": (robot_check, "check actual input delivery against a capability contract"),
    "verify-task": (verify_task, "score observed trial outcomes independently of controller flags"),
    "edge": (edge, "inspect a local model or compare two inference replays"),
}

ASSETS = Path(__file__).resolve().parent / "assets"


def show(item):
    print(json.dumps(item, indent=2, allow_nan=False, ensure_ascii=False))


def doctor():
    from .streams import Profile
    from .timing import file_audit

    profile = Profile.load(ASSETS / "demo.json")
    results = file_audit(ASSETS / "demo.mcap", profile)
    versions = {}
    for name in (
        "exokern-birch",
        "mcap",
        "Pillow",
        "rosbags",
        "opencv-python",
        "opencv-python-headless",
        "opencv-contrib-python",
        "opencv-contrib-python-headless",
        "gym-pusht",
        "pygame",
        "pygame-ce",
        "pyarrow",
        "av",
        "lerobot",
        "huggingface-hub",
        "accelerate",
        "torch",
        "onnx",
        "onnxscript",
        "onnxruntime",
        "isaaclab",
        "isaacsim",
        "newton",
        "warp-lang",
        "mujoco",
        "scikit-learn",
        "pin",
        "scipy",
        "defusedxml",
    ):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    warnings = []
    notes = []
    if (
        versions["gym-pusht"]
        and versions["pygame-ce"]
        and versions["opencv-python-headless"]
        and not versions["pygame"]
        and not versions["opencv-python"]
    ):
        notes.append(
            "PushT uses pygame-ce and opencv-python-headless. Dependency checkers can report "
            "the original distribution names as missing. Verify with a simulator replay."
        )
    if sys.version_info < (3, 12):
        warnings.append("LeRobot export, ACT and PushT need Python 3.12 or newer.")
    if versions["pygame"] and versions["pygame-ce"]:
        warnings.append(
            "Both pygame and pygame-ce supply pygame. Use the documented uv environment for PushT."
        )
    if sum(bool(version) for name, version in versions.items() if name.startswith("opencv-")) > 1:
        warnings.append(
            "Multiple OpenCV packages provide cv2. Keep simulation dependencies in a separate "
            "environment and use only one OpenCV distribution for camera capture."
        )
    show(
        {
            "hardware": "unverified",
            "python": sys.version.split()[0],
            "packages": versions,
            "warnings": warnings,
            "compatibility_notes": notes,
            "rclpy_discoverable": util.find_spec("rclpy") is not None,
            "demo": results,
        }
    )


def serve(args):
    import uvicorn

    from .service import Replay, application
    from .station import Station, file_hash
    from .streams import Profile, capture_info, describe, samples

    demo = args.command == "demo"
    root = args.project.expanduser()
    if demo and not root.exists():
        project.initialize(
            root,
            argparse.Namespace(
                goal="Explore a simulated connector transfer",
                id="demo",
                lang=args.lang,
                track="engineering",
                demo=True,
            ),
        )
    live = args.command == "observe"
    source_file = None if live else ASSETS / "demo.mcap" if demo else args.recording
    profile = (
        Profile.load(ASSETS / "demo.json" if demo else args.profile)
        if demo or args.profile
        else describe(source_file)[0]
    )
    origin = "simulation" if demo else ("live" if live else "replay")
    group = None
    original_digest = None
    if source_file:
        original_digest = file_hash(source_file)
        original = capture_info(source_file, profile)
        group = original.get("source_id") or original.get("source_sha256") or original_digest
        if profile.method.casefold() == "simulation" or original.get("origin") == "simulation":
            origin = "simulation"
    from .timing import read_evidence

    station = Station(
        root,
        profile,
        origin=origin,
        source_id=group,
        source_window_ns=original.get("source_window_ns") if source_file else None,
        original_sha256=original_digest,
        timing=read_evidence(args.timing) if live else original.get("timing"),
        diagnostic=False if live else original.get("diagnostic", False),
    )
    try:
        if origin == "replay":
            from .timing import file_audit

            station.source_report = file_audit(source_file, profile)["timing"]
        if live:
            from .observe import Observer

            if args.ros2:
                if args.camera:
                    raise ValueError("map ROS camera topics in the ROS binding file")
                from .ros import subscription

                read = subscription(profile, engineer.read_json(args.ros2.read_bytes()))
                source = Observer(station, read=read)
            else:
                source = Observer(station, sys.stdin.buffer, args.camera)
        else:

            def replay_samples():
                engineer.require(file_hash(source_file) == original_digest, "recording changed")
                yield from samples(source_file, profile, decode=False)
                engineer.require(file_hash(source_file) == original_digest, "recording changed")

            source = Replay(station, replay_samples)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", args.port))
            sock.listen(64)
            host = "127.0.0.1:" + str(sock.getsockname()[1])
            token = secrets.token_urlsafe(32)
            app = application(station, host, token, source)
            link = f"http://{host}/#key={token}"
            config = uvicorn.Config(
                app,
                log_level="warning",
                access_log=False,
                proxy_headers=False,
                ws="none",
                server_header=False,
                timeout_keep_alive=5,
                timeout_graceful_shutdown=10,
            )
            print(link, flush=True)
            if not args.no_browser:
                webbrowser.open(link)
            try:
                uvicorn.Server(config).run(sockets=[sock])
            except KeyboardInterrupt:
                # Uvicorn can re-raise the terminal interrupt after its lifespan cleanup.
                # Station.close below also handles an interrupt during startup.
                return
    finally:
        station.close()


def parser():
    cli = argparse.ArgumentParser(prog="birch", description=__doc__)
    cli.add_argument("--version", action="version", version=metadata.version("exokern-birch"))
    subs = cli.add_subparsers(dest="command", required=True)
    for name, (_, description) in PORTABLE.items():
        subs.add_parser(name, help=description)
    infer = subs.add_parser("infer", help="run a local LeRobot ACT checkpoint on recorded inputs")
    for name in ("checkpoint", "dataset", "mapping", "output"):
        infer.add_argument(name, type=Path)
    subs.add_parser("infer-onnx", help="run converted ACT on replay data without Torch")
    vq = subs.add_parser(
        "export-vqbet", help="verify single-camera VQ-BeT on every frame in a separate CPU Python"
    )
    for name in ("checkpoint", "mapping", "output"):
        vq.add_argument(name, type=Path)
    vq.add_argument("--verify-on", type=Path, required=True, metavar="DATASET")
    vq.add_argument("--runtime-python", type=Path, required=True)
    vq.add_argument(
        "--save-replay",
        type=Path,
        metavar="PRIVATE_DIR",
        help="retain all private RGB frames, states and targets separately for CPU transfer",
    )
    vq.add_argument(
        "--max-error",
        type=float,
        nargs="+",
        help="with --save-replay, maximum target error per action axis in order",
    )
    export_onnx = subs.add_parser(
        "export-onnx", help="export a reviewed ACT checkpoint for CPU replay"
    )
    for name in ("checkpoint", "mapping", "output"):
        export_onnx.add_argument(name, type=Path)
    export_onnx.add_argument(
        "--standalone",
        action="store_true",
        help="include deploy.py with predict(state, images), NumPy and ONNX Runtime required",
    )
    export_onnx.add_argument(
        "--verify-on",
        type=Path,
        metavar="DATASET",
        help="check standalone predictions against LeRobot on 16 spread-out frames or fewer",
    )
    export_onnx.add_argument(
        "--verify-all",
        action="store_true",
        help="with --verify-on, check every recorded frame in batches, including all action steps",
    )
    export_onnx.add_argument(
        "--optimization",
        choices=["default", "disabled"],
        help="with --verify-on, pin ONNX Runtime graph optimization for both replay and deploy.py",
    )
    export_onnx.add_argument(
        "--runtime-python",
        type=Path,
        metavar="PYTHON",
        help="trusted Python 3.11+ with NumPy and ONNX Runtime, without training packages",
    )
    export_onnx.add_argument(
        "--max-error",
        type=float,
        nargs="+",
        metavar="LIMIT",
        help="one absolute error limit per action axis, in the mapped units",
    )
    export_onnx.add_argument(
        "--also-verify",
        choices=["coreml-cpu"],
        help="with --verify-on, require both portable CPU and this provider to pass",
    )
    export_onnx.epilog = (
        "MAP.json needs robot (dataset robot_type), fps, steps (n_action_steps), "
        "state and action objects with names and units as ordered lists plus semantics as text, "
        "and images from policy key to recorded source name. "
        "Use dataset meta/info.json for names, preserving the explicit order in a single named group. "
        "With --verify-on, use all three verification flags. This includes --standalone. "
        "Verify deploy_sha256 before importing deploy.py. No actuation or approval."
    )
    infer.add_argument(
        "--save-inputs",
        action="store_true",
        help="retain private replay inputs for offline comparison",
    )
    window = infer.add_mutually_exclusive_group()
    window.add_argument(
        "--frames", type=int, default=10, help="contiguous frames in one episode, default 10"
    )
    window.add_argument(
        "--frames-per-episode",
        type=int,
        metavar="N",
        help="replay N adjacent frames at each episode center, at least 2 each and 10000 total at most",
    )
    window.add_argument(
        "--all-episodes",
        action="store_true",
        help="replay every episode with separate clock audits and policy resets, up to 10,000 samples",
    )
    infer.add_argument(
        "--start", type=int, default=0, help="first frame index within the local dataset"
    )
    infer.add_argument("--threads", type=int, default=2)
    infer.add_argument("--device", choices=("cpu", "cuda", "mps"), default="cpu")
    subs.add_parser(
        "doctor", help="check the installed package and replay data without probing devices"
    )
    reach = subs.add_parser(
        "reach", help="find and cross-check a static tool-pose witness in a bounded URDF chain"
    )
    reach.add_argument("urdf", type=Path)
    reach.add_argument("pose", type=Path)
    landmarks = subs.add_parser(
        "landmarks", help="distinguish a rigid 3D correction from a possible time offset"
    )
    landmarks.add_argument("points", type=Path)
    workspace = subs.add_parser("workspace", help="set the local project name and optional logo")
    workspace.add_argument("project", type=Path)
    workspace.add_argument("--name")
    workspace.add_argument("--logo", type=Path)
    workspace.add_argument("--reset", action="store_true")
    practice = subs.add_parser(
        "practice", help="record, fit and compare simulated transfers on unseen starts"
    )
    practice.add_argument("project", type=Path)
    practice.add_argument("--lang", choices=["de", "en"], default="en")
    mode = practice.add_mutually_exclusive_group()
    mode.add_argument(
        "--verify",
        action="store_true",
        help="re-evaluate a saved exercise without the demonstrator",
    )
    mode.add_argument(
        "--stress", action="store_true", help="compare all methods with known perception offsets"
    )
    practice.add_argument(
        "--offset-mm",
        type=float,
        nargs=2,
        metavar=("DX", "DY"),
        help="bias the rendered observation in the base frame",
    )
    mode.add_argument(
        "--render",
        type=Path,
        metavar="OUTPUT.mcap",
        help="render the two simulated cameras for a held-out attempt",
    )
    practice.add_argument("--trial", type=int, help="held-out start to render, from 1 to 8")
    practice.add_argument(
        "--method", choices=("regression", "nearest", "reference"), help="controller to render"
    )
    demo = subs.add_parser("demo", help="open a local simulation, no robot required")
    demo.add_argument("--project", type=Path, default=Path.home() / ".birch" / "simulation")
    demo.add_argument("--lang", choices=["en", "de"], default="en")
    replay = subs.add_parser("replay", help="inspect a recorded MCAP with its signal profile")
    replay.add_argument("project", type=Path)
    replay.add_argument(
        "profile", type=Path, nargs="?", help="optional independent copy of the embedded profile"
    )
    replay.add_argument("recording", type=Path)
    observer = subs.add_parser(
        "observe", help="capture incoming measurement streams without controller access"
    )
    observer.add_argument("project", type=Path)
    observer.add_argument("profile", type=Path)
    choice = observer.add_mutually_exclusive_group(required=True)
    choice.add_argument(
        "--ros2",
        type=Path,
        metavar="TOPICS",
        help="subscribe only to the named ROS 2 observation topics",
    )
    choice.add_argument(
        "--stdin", action="store_true", help="read a continuous local JSON Lines pipe"
    )
    observer.add_argument(
        "--camera",
        action="append",
        default=[],
        metavar="NAME=INDEX",
        help="explicit local camera, host arrival time only",
    )
    for command in (demo, replay, observer):
        command.add_argument("--no-browser", action="store_true")
        command.add_argument("--port", type=int, default=0)
    inspect = subs.add_parser("inspect", help="audit an existing native capture offline")
    plan = subs.add_parser(
        "plan", help="check a recording profile, pilot signals and local storage budget"
    )
    plan.add_argument("profile", type=Path)
    plan.add_argument("--episodes", required=True, type=int)
    plan.add_argument("--seconds", required=True, type=float)
    plan.add_argument("--pilot", type=Path, help="representative MCAP using this profile")
    plan.add_argument(
        "--storage", type=Path, help="check free space on this existing local directory"
    )
    plan.add_argument("--copies", type=int, default=2)
    plan.add_argument("--extra-percent", type=int, default=20)
    survey = subs.add_parser(
        "survey", help="inspect topics, layouts, timing and gaps in a local ROS 2 bag"
    )
    survey.add_argument("bag", type=Path)
    trace = subs.add_parser(
        "trace-ros",
        help="compare a saved ROS snapshot and recorded headers against a required input",
    )
    for name in ("model", "snapshot", "bag", "binding"):
        trace.add_argument(name, type=Path)
    trace.add_argument(
        "--control", type=Path, help="test an alternate binding on the same snapshot and bag"
    )
    convert = subs.add_parser(
        "import-rosbag", help="convert ROS 2 data to a new observation MCAP without running ROS"
    )
    inspect.add_argument(
        "profile", type=Path, nargs="?", help="optional independent copy of the embedded profile"
    )
    convert.add_argument("profile", type=Path)
    inspect.add_argument("recording", type=Path)
    convert.add_argument("topics", type=Path)
    convert.add_argument("bag", type=Path)
    convert.add_argument("output", type=Path)
    convert.add_argument("--from-ns", type=int, default=0)
    convert.add_argument("--until-ns", type=int, default=2**63)
    lines = subs.add_parser(
        "import-lines", help="convert a local JSON Lines recording to a new MCAP"
    )
    lines.add_argument("profile", type=Path)
    lines.add_argument("input", type=Path)
    lines.add_argument("output", type=Path)
    lines.add_argument(
        "--source-id", required=True, help="stable ID of the original demonstration across formats"
    )
    clock = subs.add_parser(
        "preflight", help="check clock sources and independent reference events before a series"
    )
    clock.add_argument("profile", type=Path)
    clock.add_argument(
        "--template", type=Path, help="write a blank timing evidence file for this profile"
    )
    events = subs.add_parser(
        "sync-events",
        help="measure independent flag and image reference pulses in a diagnostic MCAP",
    )
    for key in ("pilot", "config", "output"):
        events.add_argument(key, type=Path)
    for command in (clock, observer, plan, lines, convert):
        command.add_argument(
            "--timing", type=Path, help="local reference evidence for the current session"
        )
    review = subs.add_parser(
        "review", help="register a reviewed native capture in a project without opening a browser"
    )
    review.add_argument("project", type=Path)
    review.add_argument("recording", type=Path)
    review.add_argument("--sha256", required=True, help="capture digest returned by inspect")
    review.add_argument("--decision", choices=["keep", "failed", "discard"], required=True)
    review.add_argument("--tag", action="append", default=[], metavar="KEY=VALUE")
    review.add_argument("--note", default="")
    audit = subs.add_parser(
        "audit", help="recheck reviewed observations, duplicates, motion and coverage"
    )
    outcome = subs.add_parser(
        "outcome", help="check and index an independent measurement in evidence/outcomes/ID.json"
    )
    outcome.add_argument("project", type=Path)
    outcome.add_argument("id")
    export_cmd = subs.add_parser(
        "export", help="write a new, local LeRobot dataset from eligible demonstrations"
    )
    for command in (audit, export_cmd):
        command.add_argument("project", type=Path)
        command.add_argument("--profile", type=Path, help="select one signal contract")
        command.add_argument(
            "--allow-derived",
            action="store_true",
            help="include independently reviewed derived targets",
        )
    export_cmd.add_argument("output", type=Path)
    export_cmd.add_argument(
        "--fps", type=int, help="default to the slowest declared rate rounded down"
    )
    train = subs.add_parser("train", help="fit a local, state-only action forecasting baseline")
    evaluate = subs.add_parser(
        "evaluate", help="evaluate saved numerical weights against their original holdout"
    )
    dataset = subs.add_parser(
        "dataset", help="verify numerical columns and episode ownership in LeRobot v3"
    )
    dataset.add_argument(
        "--images",
        action="store_true",
        help="also decode the RGB cameras and check video intervals",
    )
    split = subs.add_parser(
        "split-lerobot",
        help="reserve whole sources in separate LeRobot train and holdout directories",
    )
    split.add_argument("dataset", type=Path)
    split.add_argument("output", type=Path)
    split.add_argument("--groups", type=Path, help="original demonstration IDs by episode")
    split.add_argument("--view", help="representation in a multi-view group file")
    split.add_argument("--seed", default="exokern-v1")
    split.add_argument(
        "--holdout", type=int, help="number of original groups reserved for evaluation"
    )
    for cmd in (train, evaluate, dataset):
        cmd.add_argument("dataset", type=Path)
    for cmd in (train, evaluate):
        cmd.add_argument("run", type=Path)
    for cmd in (train, dataset):
        cmd.add_argument("--groups", type=Path, help="original-source IDs by episode (JSON)")
        cmd.add_argument(
            "--view", help="select a representation when using a multi-view group file"
        )
        cmd.add_argument(
            "--declared-only",
            action="store_true",
            help="after inspection, use the episode metadata to exclude non-owning duplicate rows",
        )
    train.add_argument("--seed", default="exokern-v1")
    train.add_argument("--history", type=int, default=1)
    train.add_argument("--horizon", type=int, default=1)
    train.add_argument(
        "--holdout",
        type=int,
        help="number of complete source groups to reserve, default about 20 percent",
    )
    train.add_argument("--alpha", type=float, default=1.0)
    learn = subs.add_parser(
        "train-act", help="train a small visual LeRobot ACT on CPU with explicit budgets"
    )
    validate_act = subs.add_parser(
        "evaluate-act", help="test the saved ACT policy on its original held-out recordings"
    )
    for cmd in (learn, validate_act):
        cmd.add_argument("dataset", type=Path)
        cmd.add_argument("run", type=Path)
    learn.add_argument(
        "--steps", type=int, required=True, help="target total steps including any resumed steps"
    )
    learn.add_argument(
        "--seconds", type=int, required=True, help="stop between optimization steps after this time"
    )
    learn.add_argument("--groups", type=Path)
    learn.add_argument("--view")
    learn.add_argument("--seed", type=int, default=42)
    learn.add_argument("--holdout", type=int)
    learn.add_argument("--threads", type=int, default=2)
    learn.add_argument("--batch-size", type=int, default=4)
    learn.add_argument("--chunk", type=int, default=4)
    learn.add_argument("--side", type=int, default=64)
    learn.add_argument("--eval-count", type=int, default=16)
    learn.add_argument("--checkpoint-every", type=int, default=50)
    learn.add_argument("--resume", type=Path, metavar="CHECKPOINT")
    pusht = subs.add_parser(
        "simulate-pusht", help="exercise a trained PushT policy only in its Gymnasium simulator"
    )
    pusht.add_argument("dataset", type=Path)
    pusht.add_argument("run", type=Path)
    pusht.add_argument("--seeds", nargs="+", type=int, required=True)
    pusht.add_argument("--steps", type=int, default=300)
    from .candidates import DEFAULT, POLICIES

    compare = subs.add_parser(
        "compare-pusht", help="evaluate pinned, published policies in matched simulated trials"
    )
    compare.add_argument("models", type=Path, help="directory for model weights")
    compare.add_argument("output", type=Path)
    compare.add_argument("--seeds", nargs="+", type=int, required=True)
    compare.add_argument("--steps", type=int, default=300)
    compare.add_argument("--threads", type=int, default=2)
    compare.add_argument(
        "--act-execute",
        type=int,
        metavar="N",
        help="also test the same ACT checkpoint with a new observation after N actions (evaluation only)",
    )
    compare.add_argument(
        "--policies",
        nargs="+",
        choices=POLICIES,
        default=DEFAULT,
        help="defaults to ACT and VQ-BeT. Diffusion requires an extra 1.05 GB and more CPU time",
    )
    compare.add_argument(
        "--purpose",
        choices=("evaluation", "demonstrations"),
        default="evaluation",
        help="reserve trials for evaluation by default",
    )
    curate = subs.add_parser(
        "curate-pusht", help="verify a separate simulation collection by action replay"
    )
    curate.add_argument("results", type=Path)
    curate.add_argument("project", type=Path)
    curate.add_argument("--policy", choices=POLICIES, required=True)
    verify = subs.add_parser(
        "verify-pusht", help="replay simulation actions and cross-check recorded states and results"
    )
    verify.add_argument("results", type=Path, nargs="+")
    verify.add_argument(
        "--lerobot",
        action="store_true",
        help="read local lerobot-eval output directories with --eval.recording=true (numeric replay only)",
    )
    compare.add_argument(
        "--fetch",
        action="store_true",
        help="download selected public files if absent (365 MB for the default pair)",
    )
    return cli


def arguments(argv):
    return parser().parse_args(argv)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "infer-onnx":
        from .robot_policy_deployment.scripts import edge_runtime

        sys.argv[0] += " " + sys.argv.pop(1)
        return edge_runtime.main()
    if len(sys.argv) > 1 and sys.argv[1] in PORTABLE:
        mode = sys.argv.pop(1)
        sys.argv[0] += " " + mode
        return PORTABLE[mode][0].main()
    cli = parser()
    from mcap.exceptions import McapError

    args = cli.parse_args()
    try:
        if args.command == "export-vqbet":
            from .vqbet import export

            return show(
                export(
                    args.checkpoint,
                    args.mapping,
                    args.output,
                    args.verify_on,
                    args.runtime_python,
                    save_replay=args.save_replay,
                    max_error=args.max_error,
                )
            )
        if args.command == "export-onnx":
            from .onnx_export import convert

            check = (args.verify_on, args.runtime_python, args.max_error)
            if (
                args.also_verify
                or args.verify_all
                or args.optimization
                or any(v is not None for v in check)
            ):
                if None in check:
                    cli.error("verification requires --verify-on, --runtime-python and --max-error")
                from .verify_export import verified

                return show(
                    verified(
                        args.checkpoint,
                        args.mapping,
                        args.output,
                        *check,
                        also_verify=args.also_verify,
                        verify_all=args.verify_all,
                        optimization=args.optimization or "default",
                    )
                )

            return show(
                convert(args.checkpoint, args.mapping, args.output, standalone=args.standalone)
            )
        if args.command == "infer":
            from .inference import replay

            return show(
                replay(
                    args.checkpoint,
                    args.dataset,
                    args.mapping,
                    args.output,
                    args.frames,
                    args.start,
                    args.threads,
                    args.device,
                    args.save_inputs,
                    args.all_episodes,
                    args.frames_per_episode,
                )
            )
        if args.command == "doctor":
            return doctor()
        if args.command == "reach":
            from .reach import solve

            return show(solve(args.urdf, args.pose))
        if args.command == "landmarks":
            from .landmarks import evaluate

            return show(evaluate(args.points))
        if args.command == "practice":
            try:
                from . import practice
            except ImportError as exc:
                raise ValueError("install the simulation extra for the transfer exercise") from exc
            if args.render:
                return show(
                    practice.render_trial(
                        args.project,
                        args.render,
                        1 if args.trial is None else args.trial,
                        args.method or "regression",
                        args.offset_mm or (0.0, 0.0),
                    )
                )
            if args.trial is not None or args.method or args.offset_mm:
                raise ValueError("--trial, --method and --offset-mm require --render")
            if args.stress:
                return show(practice.stress(args.project))
            report = (
                practice.verify(args.project)
                if args.verify
                else practice.run(args.project, lang=args.lang)
            )
            return show(
                {
                    k: v
                    for k, v in report.items()
                    if k
                    not in (
                        "attempts",
                        "fit_poses",
                        "negative_controls",
                        "test_poses",
                        "context",
                        "takes",
                    )
                }
                | ({"starts": len(report["test_poses"])} if "test_poses" in report else {})
            )
        if args.command == "workspace":
            from .workspace import configure

            return show(configure(args))
        if args.command == "sync-events":
            from .reference import detect

            return show(detect(args.pilot, args.config, args.output))
        if args.command == "preflight":
            from .streams import Profile
            from .timing import preflight, read_evidence, template

            profile = Profile.load(args.profile)
            if args.template:
                template(profile, args.template)
            return show(
                preflight(
                    profile,
                    read_evidence(args.timing),
                    simulation=profile.method.casefold() == "simulation",
                )
            )
        if args.command == "plan":
            import shutil

            from .planning import plan
            from .streams import Profile
            from .timing import read_evidence

            if args.storage and not args.storage.is_dir():
                raise ValueError("specify an existing recording directory")
            available = shutil.disk_usage(args.storage).free if args.storage else None
            return show(
                plan(
                    Profile.load(args.profile),
                    episodes=args.episodes,
                    seconds=args.seconds,
                    pilot=args.pilot,
                    available=available,
                    copies=args.copies,
                    extra_percent=args.extra_percent,
                    timing=read_evidence(args.timing),
                )
            )
        if args.command == "survey":
            from .ros import survey

            return show(survey(args.bag))
        if args.command == "trace-ros":
            from .ros import trace

            return show(
                trace(args.model, args.snapshot, args.bag, args.binding, control=args.control)
            )
        if args.command in ("inspect", "review", "import-lines", "import-rosbag"):
            from .intake import convert_lines, inspect, review
            from .streams import Profile

            if args.command == "review":
                return show(
                    review(
                        args.project,
                        args.recording,
                        args.sha256,
                        args.decision,
                        args.tag,
                        args.note,
                    )
                )
            profile = Profile.load(args.profile) if args.profile else None
            if args.command == "inspect":
                return show(inspect(args.recording, profile))
            if args.command == "import-lines":
                from .timing import read_evidence

                return show(
                    convert_lines(
                        args.input,
                        profile,
                        args.output,
                        args.source_id,
                        timing=read_evidence(args.timing),
                    )
                )
            from .ros import convert_bag
            from .timing import read_evidence

            return show(
                convert_bag(
                    args.bag,
                    profile,
                    engineer.read_json(args.topics.read_bytes()),
                    args.output,
                    args.from_ns,
                    args.until_ns,
                    timing=read_evidence(args.timing),
                )
            )
        if args.command == "outcome":
            from .outcomes import assess

            return show(assess(args.project, args.id))
        if args.command in ("audit", "export"):
            from .curation import audit
            from .streams import Profile

            profile = Profile.load(args.profile) if args.profile else None
            if args.command == "audit":
                return show(audit(args.project, profile=profile, allow_derived=args.allow_derived))
            from .export import export

            return show(
                export(
                    args.project,
                    args.output,
                    profile=profile,
                    fps=args.fps,
                    allow_derived=args.allow_derived,
                )
            )
        if args.command in ("dataset", "train", "evaluate", "split-lerobot"):
            from . import dataset, policy

            if args.command == "evaluate":
                return show(policy.evaluate(args.dataset, args.run))
            if args.view and not args.groups:
                raise ValueError("--view needs a group map")
            groups = dataset.groups_from(args.groups, args.view) if args.groups else None
            if args.command == "split-lerobot":
                from .native import split

                return show(
                    split(
                        args.dataset,
                        args.output,
                        groups=groups,
                        seed=args.seed,
                        holdout=args.holdout,
                    )
                )
            if args.command == "dataset":
                numeric = dataset.read_numeric(
                    args.dataset, groups=groups, declared_only=args.declared_only
                )
                if args.images:
                    from .vision import inspect as media_inspection

                    return show(
                        {**numeric.report, "media": media_inspection(args.dataset, numeric)}
                    )
                return show(numeric.report)
            return show(
                policy.train(
                    args.dataset,
                    args.run,
                    history=args.history,
                    horizon=args.horizon,
                    holdout=args.holdout,
                    seed=args.seed,
                    alpha=args.alpha,
                    groups=groups,
                    declared_only=args.declared_only,
                )
            )
        if args.command in ("train-act", "evaluate-act"):
            from . import act, dataset

            if args.command == "evaluate-act":
                return show(act.evaluate(args.dataset, args.run))
            if args.view and not args.groups:
                raise ValueError("--view needs a group map")
            groups = dataset.groups_from(args.groups, args.view) if args.groups else None
            return show(
                act.run(
                    args.dataset,
                    args.run,
                    steps=args.steps,
                    seconds=args.seconds,
                    seed=args.seed,
                    groups=groups,
                    holdout=args.holdout,
                    threads=args.threads,
                    side=args.side,
                    batch_size=args.batch_size,
                    chunk=args.chunk,
                    eval_count=args.eval_count,
                    checkpoint_every=args.checkpoint_every,
                    resume=args.resume,
                )
            )
        if args.command == "simulate-pusht":
            from .pusht import rollout

            return show(rollout(args.dataset, args.run, seeds=args.seeds, steps=args.steps))
        if args.command == "compare-pusht":
            from .candidates import compare

            return show(
                compare(
                    args.models,
                    args.output,
                    seeds=args.seeds,
                    steps=args.steps,
                    fetch=args.fetch,
                    threads=args.threads,
                    purpose=args.purpose,
                    policies=args.policies,
                    act_execute=args.act_execute,
                )
            )
        if args.command == "curate-pusht":
            from .candidates import curate

            return show(curate(args.results, args.project, args.policy))
        if args.command == "verify-pusht":
            if args.lerobot:
                from .lerobot_eval import verify_evaluations

                return show(verify_evaluations(args.results))
            from .candidates import verify_runs

            return show(verify_runs(args.results))
        if not 0 <= args.port < 65536:
            raise ValueError("invalid port")
        serve(args)
    except (OSError, ValueError, KeyError, RuntimeError, TypeError, McapError, EOFError) as exc:
        cli.error(str(exc))
