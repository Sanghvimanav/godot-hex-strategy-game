"""Inspect local Arena evidence without changing controller state."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sqlite3

from arena_dashboard import BAD_INPUT
from research_controller import Controller
from research_evidence import load_controller, load_screen, verify_conduct
from research_execution import OUTCOME, private_root
from research_league import DOCS, leaderboard, summary
from research_resources import budget_summary
from research_learning import learning_summary
import weakness_report
from research_status import overview


class Snapshot(Controller):
    """Pin report and replay reads to the same immutable journal generation."""

    def __init__(self, root):
        super().__init__(root)
        private_root(self)
        if self.history.is_symlink():
            raise ValueError("Unsafe journal")
        self.state = self.read_snapshot()

    def status(self):
        return self.state

    def indexed_events(self):
        path = self.root / "queue.sqlite"
        events = self.state["events"]
        if path.is_symlink():
            return "unavailable", events
        if not path.exists():
            return "missing", events
        try:
            with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                rows = db.execute("SELECT event FROM events ORDER BY sequence")
                indexed = [json.loads(row[0]) for row in rows]
                if indexed == events:
                    return "fresh", indexed
                return "stale", events
        except BAD_INPUT + (sqlite3.Error,):
            return "unavailable", events


def screen_run(folder):
    paths = [folder / name for name in ("manifest.json", "traces.jsonl", "plan.json")]
    paths.append(folder.parent / "records" / (folder.name + ".json"))
    if (folder.is_symlink() or any(path.resolve() != folder.parent.resolve() / path.relative_to(folder.parent)
                                   for path in paths)):
        raise ValueError("Unsafe screen")
    record, manifest, traces = load_screen(folder)
    if record["experiment_id"] != folder.name or record["status"] != "completed":
        raise ValueError("Mismatched record")
    return dict(record=record, games=manifest["games"]), traces


def game_summary(game):
    return dict(id=game["game_id"], family=game["base_scenario_id"], side=game["challenger_group"],
                result=OUTCOME[game["winner_agent"]], turns=game["turns_played"],
                reason=game["termination_reason"])


def experiment(run):
    record, games = run["record"], run["games"]
    frozen = record["frozen_conditions"]
    profiles = [json.loads(frozen[k]["configuration"])["name"] for k in ("challenger", "handwritten_evaluator")]
    if not all(re.fullmatch("[a-zA-Z0-9_-]+", p) for p in profiles):
        raise ValueError("Unsupported profile")
    return dict(id=record["experiment_id"], status=record["status"], candidate=profiles[0],
                opponent=profiles[1], stats=summary(games), games=[game_summary(g) for g in games],
                at=record["measurements"][0]["recorded_at"] if record["measurements"] else None)


def reviewed_weaknesses(pairs, controller, runs):
    state = controller.status()
    items = state["experiments"]
    reviews = {e["experiment_id"]: e for e in state["events"] if e["action"] == "iteration"}
    findings = []
    failed = False
    for control, trial in pairs:
        item = items[trial]
        if trial not in reviews or item["plan"].get("iteration", {}).get("control") != control:
            continue
        event = reviews[trial]
        decision = event["decision"]
        refs = []
        for arm in (control, trial):
            sha = runs[arm]["sha256"]
            if "arena:" + sha not in items[arm]["evidence"]:
                raise ValueError("Unlinked review evidence")
            refs.append(items[arm]["attempt_id"] + ":" + sha)
        if event["attempt_id"] != item["attempt_id"] or decision["evidence"] != refs:
            raise ValueError("Stale review evidence")
        # The matched reader validates finding codes and emits only game references and flags.
        for finding in decision["findings"]:
            if finding["experiment_id"] != trial:
                raise ValueError("Finding belongs to a different trial")
            findings.append(finding)
        failed |= decision["regression_review"] == "Failed"
    report = weakness_report.report(pairs, controller, findings)
    if failed:
        report["blocks"].append("regression_failed")
    return report


class Dashboard:
    def __init__(self, root=None, screens=(), roster=None, pairs=(), *, probe=None):
        self.probe = probe
        if root and screens:
            raise ValueError("Select one evidence pool")
        self.root = root
        self.pairs = list(pairs)
        self.screens = {p.name: p for p in screens}
        self.roster = roster if roster is not None else json.loads((DOCS / "research-league.json").read_text())

    def slot_preview(self, record, rehearsal):
        """Inspect a planned slot fixture separately from the measured leaderboard."""
        from proposal_r04 import slot_references
        from research_comparison import report

        if not self.root or not Snapshot(self.root).status().get("simulation"):
            raise ValueError("expected an isolated controller simulation")
        models = slot_references(self.root, record, rehearsal)
        return dict(id=record["experiment_id"], report=report(record, {}), models=models,
                    slots=record["frozen_conditions"]["controls"]["slots"])

    def summary(self):
        data = dict(mode="unavailable", index="unavailable", resources=None, experiments=[],
                    archive=not self.root, league=None, weaknesses=None, pool="development" if self.root else "validation")
        now = datetime.now(timezone.utc)
        runs = {}
        if self.root:
            try:
                controller = Snapshot(self.root)
                index, events = controller.indexed_events()
                data.update(mode=controller.status()["mode"], index=index,
                            resources=budget_summary(events, now),
                            learning=learning_summary(self.root, events))
                items = controller.status()["experiments"]
                closed = {arm for event in events if event["action"] == "iteration"
                          for arm in event["decision"].get("closed_arms", [])}
            except BAD_INPUT:
                data["operations"] = overview(data, self.roster, now)
                return data
        else:
            items = self.screens
        for exp, item in items.items():
            row = dict(id=exp if re.fullmatch("exp-[a-z0-9-]+", exp) else "Unknown", status="unavailable")
            data["experiments"].append(row)
            try:
                pool = item["plan"]["pool"] if self.root else "validation"
                if pool not in ("development", "validation"):
                    raise ValueError("Unsupported evidence pool")
                row["pool"] = pool
                runs.setdefault(pool, [])
                if self.root:
                    attempt = item["attempt_id"]
                    row.update(limit=item["plan"]["budget"]["games"])
                    actions = {e["action"] for e in events if e.get("attempt") == attempt}
                    if not actions:
                        row.update(status="closed" if exp in closed else "planned")
                        continue
                    if "offline" in actions:
                        run, _ = load_controller(controller, exp)
                    else:
                        # Live Arena attempts may still be in progress.
                        run = controller.report(exp)
                        for game in run["games"]:
                            trace = controller.replay(exp, game["game_id"])
                            verify_conduct(run["record"], game, trace, *trace["history"])
                else:
                    run, _ = screen_run(item)
                row.update(experiment(run))
                if row["status"] == "completed":
                    runs[pool].append(run)
            except BAD_INPUT:
                continue
        if not runs:
            runs[data["pool"]] = []
        leagues = {}
        for pool, reports in runs.items():
            try:
                board = leaderboard(self.roster, reports)
                for row in board["leaderboard"]:
                    del row["categories"]  # The viewer uses per-opponent splits only.
                league = {key: board[key] for key in ("leaderboard", "experiments", "comparisons")}
                league["reference"] = self.roster["opponents"]["strongest_research"][0]["name"]
                leagues[pool] = league
            except BAD_INPUT:
                leagues[pool] = None
        if len(leagues) == 1:
            data["pool"], data["league"] = next(iter(leagues.items()))
        else:
            data.update(pool="mixed", leagues=leagues)
        if self.pairs:
            try:
                verified = {r["record"]["experiment_id"]: r for reports in runs.values() for r in reports}
                if any(exp not in verified for pair in self.pairs for exp in pair):
                    raise ValueError("Missing pair")
                if self.root:
                    data["weaknesses"] = reviewed_weaknesses(self.pairs, controller, verified)
                else:
                    paths = [(self.screens[a], self.screens[b]) for a, b in self.pairs]
                    data["weaknesses"] = weakness_report.report(paths)
                data["arms"] = self.pairs[0]
            except BAD_INPUT + (ArithmeticError,):
                data["weaknesses"] = "unavailable"
        if self.root:
            data["operations"] = overview(data, self.roster, now, controller, self.probe)
        return data

    def replay(self, exp, game_id):
        if self.root:
            controller = Snapshot(self.root)
            trace = controller.replay(exp, game_id)
            run = controller.report(exp)
            game, = [g for g in run["games"] if g["game_id"] == game_id]
            verify_conduct(run["record"], game, trace, *trace["history"])
        else:
            _, traces = screen_run(self.screens[exp])
            trace, = [t for t in traces if t["game_id"] == game_id]
        frames = []
        for turn in trace["history"]:
            state = turn.get("state_before", {})
            units = [dict(side=g["name"], name=Path(u["def_path"]).stem, cell=u["cell"],
                          id=u["unit_id"], hp=u["health"])
                     for g in state.get("groups", []) for u in g["units"] if u["health"] > 0]
            orders = [dict(side=s, id=a["unit_id"], action=a["action_key"], target=a["end_point"])
                      for s in ("terran", "zerg") for a in turn[s + "_actions"]]
            frames.append(dict(units=units, orders=orders, commands=state.get("command_hexes", {}),
                               radius=state.get("arena_metadata", {}).get("hex_radius")))
        return frames


FILES = {"": ("research_dashboard.html", "text/html"),
         "dashboard.js": ("research_dashboard.js", "text/javascript"),
         "dashboard.css": ("research_dashboard.css", "text/css"),
         "arena.css": ("arena_dashboard.css", "text/css")}


class Viewer(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # No private URLs in logs.

    def do_GET(self):
        host = "127.0.0.1:" + str(self.server.server_port)
        if (self.headers.get("Host") != host or self.headers.get("Origin", "http://" + host) != "http://" + host
                or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            return self.send_error(403)
        if not self.path.startswith(self.server.prefix):
            return self.send_error(404)
        key = self.path[len(self.server.prefix):]
        try:
            if key in FILES:
                name, kind = FILES[key]
                body = Path(__file__).with_name(name).read_bytes()
            else:
                kind = "application/json"
                replay = re.fullmatch("replay/(exp-[a-z0-9-]+)/([a-z0-9_-]+)", key)
                if replay:
                    data = self.server.dashboard.replay(*replay.groups())
                elif key == "summary.json":
                    data = self.server.dashboard.summary()
                else:
                    return self.send_error(404)
                body = json.dumps(data, allow_nan=False).encode()
        except BAD_INPUT:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)


def viewer(dashboard, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Viewer)
    server.prefix = "/" + secrets.token_urlsafe(24) + "/"
    server.dashboard = dashboard
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--root", type=Path)
    source.add_argument("--screen", type=Path, action="append", default=[])
    source.add_argument("--t20", type=Path)
    parser.add_argument("--roster", type=Path, default=DOCS / "research-league.json")
    parser.add_argument("--pair", nargs=2, action="append", default=[], metavar=("CONTROL", "TRIAL"))
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if args.t20:
        for name in ("balanced", "predictive", "retreat", "rush"):
            pair = [f"exp-t20-{name}-{arm}" for arm in ("control", "selective")]
            args.pair.append(pair)
            args.screen.extend(args.t20 / exp for exp in pair)
    app = Dashboard(args.root, args.screen, json.loads(args.roster.read_text()), args.pair)
    with viewer(app, args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}{server.prefix}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
