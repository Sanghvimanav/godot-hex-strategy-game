"""Reconcile local worker fixtures through the research controller journal."""
from __future__ import annotations

import re


def _identifier(value):
    return isinstance(value, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,127}", value)


def _summary(status, experiment_id):
    if experiment_id not in status["experiments"]:
        raise ValueError("Unknown experiment")
    current = status["experiments"][experiment_id]["attempt_id"]
    assigned, results, abandoned = {}, {}, {}
    for event in status["events"]:
        if event["action"] != "recovery" or event["experiment_id"] != experiment_id:
            continue
        data, attempt = event["data"], event["attempt_id"]
        if data["kind"] == "assigned":
            assigned[attempt] = data
        elif data["kind"] in {"progress", "interrupted"}:
            if data["kind"] == "interrupted":
                abandoned[attempt] = assigned[attempt]["worker"]
            results.update(data["results"])
    games = next(iter(assigned.values()))["games"] if assigned else []
    return {
        "attempt_id": current,
        "worker": assigned.get(current, {}).get("worker"),
        "abandoned": abandoned,
        "results": results,
        "pending": [game for game in games if game not in results],
    }


class Recovery:
    def __init__(self, controller):
        self.controller = controller

    def assign(self, experiment_id, attempt_id, worker, games):
        with self.controller.locked_status() as status:
            summary = _summary(status, experiment_id)
            if status["mode"] != "running" or summary["worker"] is not None:
                raise ValueError("Worker assignment blocked")
            plan = status["experiments"][experiment_id]["plan"]
            if (plan["pool"] not in ("development", "validation") or not _identifier(worker)
                    or not isinstance(games, list) or not 0 < len(games) <= plan["budget"]["games"]
                    or not all(map(_identifier, games)) or len(set(games)) != len(games)):
                raise ValueError("Invalid worker, game list or pool")
            if summary["pending"] and games != summary["pending"]:
                raise ValueError("Retry only pending games")
            status.record_recovery(experiment_id, attempt_id, "Assigned local worker",
                                   {"kind": "assigned", "worker": worker, "games": games})

    def reconcile(self, experiment_id, attempt_id, live_workers, receipts):
        with self.controller.locked_status() as status:
            summary = _summary(status, experiment_id)
            if attempt_id != summary["attempt_id"]:
                return summary
            if not summary["worker"]:
                raise ValueError("No assigned worker")
            if not isinstance(live_workers, set) or not all(map(_identifier, live_workers)):
                raise ValueError("Verified worker inventory required")
            results = {}
            pending = set(summary["pending"])
            for item in receipts:
                if (not isinstance(item, dict) or set(item) != {"game_id", "outcome", "sha256"}
                        or not isinstance(item["game_id"], str)
                        or item["outcome"] not in ("win", "loss", "draw", "unresolved")
                        or not isinstance(item["sha256"], str)
                        or not re.fullmatch("[0-9a-f]{64}", item["sha256"])):
                    raise ValueError("Invalid compact game receipt")
                game = item["game_id"]
                if game in pending:
                    results[game] = item
                    pending.remove(game)
                elif results.get(game, summary["results"].get(game)) != item:
                    raise ValueError("Unknown or conflicting game")
            interrupted = (pending and attempt_id not in summary["abandoned"]
                           and summary["worker"] not in live_workers)
            if interrupted or results:
                reason = "Worker absent from inventory" if interrupted else "Received completed games"
                data = {"kind": "interrupted" if interrupted else "progress", "results": results}
                status.record_recovery(experiment_id, attempt_id, reason, data)
            return _summary(status, experiment_id)

    def retry(self, experiment_id, attempt_id, reason):
        with self.controller.locked_status() as status:
            summary = _summary(status, experiment_id)
            if attempt_id not in summary["abandoned"] or not summary["pending"]:
                raise ValueError("No interrupted work")
            status.record_recovery(experiment_id, attempt_id, reason, {"kind": "retry"}, retry=True)
            return _summary(status, experiment_id)
