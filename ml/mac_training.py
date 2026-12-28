"""Local, one-attempt training diagnostics. All child output stays private."""
import argparse
from contextlib import nullcontext, suppress
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

from ml.private_assessment import assessment, persist

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "hex-strategy-game"


def arguments(argv):
    parser = argparse.ArgumentParser(prog="scripts/ai train-local", allow_abbrev=False)
    parser.add_argument("kind", choices=["value", "ranked"])
    parser.add_argument("private", type=Path)
    parser.add_argument("--attempt", required=True)
    parser.add_argument("--seconds", type=int, default=3600)
    parser.add_argument("--max-games", type=int, choices=(14, 46), help="Value only (default 46)")
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--approve-training", help="Owner-approved attempt digest. Omit for dry run.")
    return parser.parse_args(argv)


def verify_private(path, directory=False):
    info = path.lstat()
    if (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600)
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size)):
        raise ValueError
    return info


def require_ac(timeout):
    supply = subprocess.check_output(["/usr/bin/pmset", "-g", "batt"], text=True,
                                     timeout=timeout, stderr=subprocess.DEVNULL)
    batteries = plistlib.loads(subprocess.check_output(
        ["/usr/sbin/ioreg", "-a", "-r", "-c", "AppleSmartBattery"], timeout=timeout, stderr=subprocess.DEVNULL))
    if (supply.splitlines()[0] != "Now drawing from 'AC Power'" or len(batteries) != 1
            or any(batteries[0].get(key) is not True for key in ("ExternalConnected", "ExternalChargeCapable"))):
        raise ValueError


class Deadline:
    def __init__(self, seconds):
        self.seconds = seconds
        self.started = time.monotonic()
        self.wall = time.time()

    def elapsed(self):
        # macOS monotonic time pauses during sleep. Keep it as a floor
        # in case the system clock moves backwards.
        return max(time.monotonic() - self.started, time.time() - self.wall)

    def remaining(self):
        if cancelled:
            raise InterruptedError
        remaining = self.seconds - self.elapsed()
        if remaining <= 0:
            raise TimeoutError
        return remaining


class Attempt:
    def __init__(self, work, engine, deadline, measured):
        self.work = work
        self.measured = measured
        self.deadline = deadline
        self.engine = [engine, "--headless", "--path", PROJECT, "--log-file", work / "godot.log"]
        self.env = dict(os.environ, HOME=str(work), TMPDIR=str(work), GODOT=engine, PYTHON=sys.executable,
                        OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                        VECLIB_MAXIMUM_THREADS="1", CUDA_VISIBLE_DEVICES="")

    def check(self):
        remaining = self.deadline.remaining()
        if self.measured:
            require_ac(min(1, remaining / 2))
            remaining = self.deadline.remaining()
        return remaining

    def run(self, command, output=None):
        self.check()
        with (self.work / "run.log").open("ab") as log:
            with (output.open("xb") if output else nullcontext(log)) as stream:
                child = subprocess.Popen(command, cwd=ROOT, env=self.env, start_new_session=True,
                                         stdin=subprocess.DEVNULL, stdout=stream, stderr=log)
                try:
                    while child.poll() is None:
                        try:
                            child.wait(timeout=min(1, self.check()))
                        except subprocess.TimeoutExpired:
                            continue
                    self.check()
                    if child.returncode:
                        raise ValueError
                finally:
                    # Include exporter helpers and inference subprocesses on every exit.
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait()


def validate_export(job, export, games):
    work = job.work
    preflight = work / "preflight.log"
    job.run([*export, "--dry-run"], preflight)
    reports = [json.loads(line) for line in preflight.read_text().splitlines() if line.startswith("{")]
    if len(reports) != 1 or reports[0].get("dry_run") is not True or reports[0].get("games") != games:
        raise ValueError


def ranked_stages(job, plan, seed, epochs):
    work = job.work
    # Godot launches the neural evaluator via bare python3. Preserve the
    # venv directory even when its interpreter symlinks to a system binary.
    bindir = Path(sys.executable).parent
    python = bindir / "python3"
    if not os.access(python, os.X_OK) or not python.samefile(sys.executable):
        raise ValueError
    job.env["PATH"] = str(bindir) + os.pathsep + job.env.get("PATH", os.defpath)
    inputs = [f"--training-plan={plan}", f"--checkpoint={work / 'checkpoint.pt'}", f"--seed-base={seed}"]
    export = [*job.engine, "res://tools/neural_policy_dataset.tscn", "--", "--preset=smoke",
              "--profile=balanced", "--shard-count=2", *inputs]
    validate_export(job, export, 4)
    if not job.measured:
        return
    shards = work / "shards"
    for index in range(2):
        job.run([*export, f"--shard-index={index}", f"--out={shards / str(index)}"])
    inputs.append(f"--shards={shards}")
    merged = work / "merged"
    job.run([sys.executable, "-m", "ml.neural_supervision", *inputs, "--output", merged])
    trainer = [sys.executable, "-m", "ml.value_model.train_ranked", *inputs,
               "--data", merged / "examples.jsonl", "--ranking-data", merged / "ranking_pairs.jsonl",
               "--split-key", "source.base_scenario_id", "--validation-fraction", "0.5",
               "--device", "cpu", "--epochs", str(epochs), "--output", work / "ranked.pt"]
    job.run([*trainer, "--preflight-only"])
    job.run(trainer, work / "metrics.json")


def value_stages(job, plan, revision, epochs, games):
    work = job.work
    export = [*job.engine, "res://tools/self_play_dataset.tscn", "--", "--preset=diverse",
              f"--training-plan={plan}", f"--rules-version={revision}", f"--max-games={games}"]
    validate_export(job, export, games)
    if not job.measured:
        return
    shards = work / "shards"
    job.run([*export, f"--out={shards}/0"])
    # The legacy merge CLI also requires a counterfactual suite. Use its
    # guarded self-play entry point directly in a supervised subprocess.
    job.run([sys.executable, "-c", """
from pathlib import Path
import sys
from ml.value_model.merge_generation_shards import merge_self_play
work, plan = map(Path, sys.argv[1:])
merge_self_play(work / 'shards', work / 'self_play', training_plan=plan)
""", work, plan])
    dataset = work / "self_play"
    play = json.loads((dataset / "manifest.json").read_bytes())
    if (play["generation_shards"] != 1 or play["games_requested"] != games or play["trace_count"] != games
            or play["games_failed"] / games > .25 or play["games_labeled"] / games < .40
            or len({g["scenario_id"] for g in play["games"] if g["labeled"]}) < 4):
        raise ValueError
    split = ["--data", dataset / "examples.jsonl", "--validation-fraction", "0.25",
             "--split-key", "source.base_scenario_id", "--seed", "0"]
    heldout = work / "heldout.jsonl"
    baseline = work / "baseline.json"
    job.run([sys.executable, "-m", "ml.value_model.export_validation_examples", *split, "--output", heldout])
    if not heldout.stat().st_size:
        raise ValueError
    job.run([*job.engine, "--script", "res://tools/export_handwritten_value_baseline.gd", "--", heldout, baseline])
    job.run([sys.executable, "-m", "ml.value_model.train", *split, "--device", "cpu", "--epochs", str(epochs),
             "--handwritten-baseline", baseline, "--output", work / "value_model.pt"], work / "metrics.json")


def record_status(work, status, deadline):
    pending = work / ".status"
    pending.write_text(json.dumps(dict(status=status, elapsed_seconds=deadline.elapsed())))
    pending.replace(work / "status.json")


def execute(args):
    deadline = Deadline(args.seconds)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.attempt):
        raise ValueError
    if not 1 <= args.seconds <= 3600 or not 1 <= args.epochs <= 60:
        raise ValueError
    verify_private(args.private, directory=True)
    private = args.private.resolve()
    if any((parent / ".git").exists() for parent in (private, *private.parents)):
        raise ValueError
    ranked = args.kind == "ranked"
    if ranked and args.max_games is not None:
        raise ValueError
    inputs = {}
    for name in (("plan.json", "checkpoint.pt", "seed-base") if ranked else ("plan.json",)):
        path = private / name
        verified = verify_private(path)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not os.path.samestat(info, verified):
                raise ValueError
            inputs[name] = stream.read()
    raw = inputs["plan.json"]
    parsed = json.loads(raw)
    if parsed["record"]["frozen_conditions"]["execution"]["worker_count"] != 1:
        raise ValueError

    if ranked:
        if not re.fullmatch(rb"[1-9][0-9]{0,9}\n?", inputs["seed-base"]):
            raise ValueError
        seed = int(inputs["seed-base"])
        if seed > 2147475728:
            raise ValueError
    elif parsed["source_id"] != "diverse-variations":
        raise ValueError

    def git(*command):
        return subprocess.check_output(["git", *command], cwd=ROOT, stderr=subprocess.DEVNULL,
                                       text=True, timeout=deadline.remaining()).strip()

    # Import creates sidecars even for tracked scripts without committed UIDs.
    # Allow only those new metadata files, never edits to a tracked UID.
    tracked = set(git("ls-files", "-z", "hex-strategy-game/*.gd").split("\0"))
    for entry in git("status", "--porcelain", "-uall", "-z").split("\0"):
        if not entry:
            continue
        uid = ROOT / entry[3:]
        if (not entry.startswith("?? ") or not entry.endswith(".gd.uid") or entry[3:-4] not in tracked
                or uid.is_symlink() or not uid.is_file() or uid.stat().st_size > 32
                or not re.fullmatch(rb"uid://[a-z0-9]+\n?", uid.read_bytes())):
            raise ValueError
    revision = git("rev-parse", "HEAD")
    report = {"kind": args.kind, "games": args.max_games or 46, "seconds": args.seconds, "epochs": args.epochs,
              "workers": 1, "incremental_usd": 0,
              "stages": ["preflight", "generate", "verify", "holdout", "baseline", "train", "assess"]}
    if ranked:
        report.update(games=4, stages=["preflight", "generate", "verify", "verify-pairs", "train", "assess"])

    def stages(job):
        for name, data in inputs.items():
            with (job.work / name).open("xb") as stream:
                stream.write(data)
                os.fchmod(stream.fileno(), 0o400)
        staged = job.work / "plan.json"
        if ranked:
            ranked_stages(job, staged, seed, args.epochs)
        else:
            value_stages(job, staged, revision, args.epochs, report["games"])

    binding = dict(report, attempt=args.attempt, private=str(private), revision=revision,
                   plan_sha256=hashlib.sha256(raw).hexdigest())
    if ranked:
        binding.update(checkpoint_sha256=hashlib.sha256(inputs["checkpoint.pt"]).hexdigest(),
                       seed_sha256=hashlib.sha256(inputs["seed-base"]).hexdigest())
    digest = hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()
    if args.approve_training is not None and args.approve_training != digest:
        raise ValueError
    engine = shutil.which(os.getenv("GODOT") or shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot")
    if not engine:
        raise ValueError
    engine = str(Path(engine).absolute())
    work = private / args.attempt
    if work.exists() or work.is_symlink():
        raise ValueError
    if args.approve_training is None:
        with tempfile.TemporaryDirectory(dir=private) as tmp:
            job = Attempt(Path(tmp), engine, deadline, False)
            stages(job)
        deadline.remaining()
        return dict(report, dry_run=True, approval_digest=digest)

    # A per-user lock spans independent checkouts and private directories.
    path = f"/tmp/hex-strategy-training-{os.getuid()}.lock"
    with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600), "w") as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise ValueError
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        job = Attempt(work, engine, deadline, True)
        job.check()
        work.mkdir(mode=0o700)
        record_status(work, "incomplete", deadline)
        try:
            persist(work / "approval.json", dict(binding, approval_digest=digest))
            stages(job)
            summary = assessment(work, args.kind, args.epochs)
            if summary["plan_sha256"] != binding["plan_sha256"] or summary["code_revision"] != "git:" + revision:
                raise ValueError
            job.check()
            persist(work / "assessment.json", summary)
            job.check()
            record_status(work, "complete", deadline)
            deadline.remaining()
        except BaseException:
            record_status(work, "incomplete", deadline)
            raise
    return dict(report, dry_run=False, status="complete")


cancelled = False


def request_stop(signum, frame):
    # Defer cancellation across Popen so cleanup always has a process group.
    global cancelled
    cancelled = True


def main(argv):
    args = arguments(argv)
    os.umask(0o077)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, request_stop)
    try:
        print(json.dumps(execute(args)))
    except (Exception, KeyboardInterrupt):
        sys.exit("Local training refused or incomplete.")
