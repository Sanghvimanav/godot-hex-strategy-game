"""Print an offline HTML report for local Experiment catalog directories."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
import json
import math
from pathlib import Path

import experiment_records as records
from handwritten_arena import verified_metrics

MONTHLY_LIMIT = Decimal(25)
UNKNOWN = "Unknown"
BAD_INPUT = (ValueError, KeyError, TypeError, OSError, AttributeError, RuntimeError, IndexError, OverflowError)
REGISTRY = json.loads(Path(records.__file__).with_name("known_datasets.json").read_text())
VALIDATION = {item["source_id"]: item["seeds"] for item in REGISTRY["datasets"] if item["pool"] == "validation"}


def usd(cost):
    return UNKNOWN if cost is None else f"${cost:.2f}"


def budget(months):
    if not months:
        return "<div>Unknown</div>"
    rows = []
    for month, costs in sorted(months.items(), reverse=True):
        spent = None if None in costs else sum(costs)
        remaining = None if spent is None else max(0, MONTHLY_LIMIT - spent)
        rows.append(f"<div><b>{month}</b> · {usd(spent)} used · {usd(remaining)} remaining</div>")
    return "".join(rows)


def evidence_path(root, record, name):
    relative = record["experiment_id"] + "/" + name
    path = root / relative
    if path.resolve() != path or not any(item["reference"] == relative for item in record["raw_evidence"]):
        raise ValueError("unlinked evidence")
    return path


def replay(root, record, metrics, manifest):
    try:
        path = evidence_path(root, record, "traces.jsonl")
        with path.open() as stream:
            observed = verified_metrics(record, manifest, [json.loads(line) for line in stream])
        if all(observed[key] == metrics[key] for key in ("counts", "champion", "challenger")):
            return f'<a href="{escape(path.as_uri())}">Replay traces ↗</a> · One JSONL line per game'
    except BAD_INPUT:
        pass
    return "Replay unavailable"


def scenarios(root, record, metrics):
    try:
        manifest = json.loads(evidence_path(root, record, "manifest.json").read_text())
        games = manifest["games"]
        outcomes = Counter(game["winner_agent"] if game["valid"] else "failed" for game in games)
        plan = record["frozen_conditions"]["plan"]
        if (not games or outcomes != Counter({k: n for k, n in metrics["counts"].items() if n})
                or manifest["code_revision"] != record["frozen_conditions"]["rules_version"]
                or any(game["scenario_seed"] not in plan["seeds"] for game in games)):
            raise ValueError("manifest mismatch")
        labels = {"challenger": "Win", "champion": "Loss", "draw": "Draw", "unresolved": "Unresolved"}
        rows = []
        for line, game in enumerate(games, 1):
            result = labels.get(game["winner_agent"], "Failed") if game["valid"] else "Failed"
            rows.append(f"""<tr><td>{line}</td><td>{escape(game["base_scenario_id"])}
                · {int(game["scenario_seed"])}</td><td>{escape(game["challenger_group"])}</td>
                <td class="{result}">{result}</td><td>{escape(game["termination_reason"])}</td></tr>""")
    except BAD_INPUT:
        return "Scenarios unavailable · Replay unavailable"
    return f"""<details><summary>Scenarios and losses · {len(games)} games</summary>
        <p>{replay(root, record, metrics, manifest)}</p>
        <div class="scroll"><table><thead><tr><th>Line</th><th>Opening</th><th>Faction</th>
        <th>Result</th><th>Ending</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>"""


def timing(player):
    value = player.get("p95_ms")
    return f"{value} ms" if type(value) in (int, float) and math.isfinite(value) and value >= 0 else UNKNOWN


def comparison(root, record, metrics, cost):
    champion = metrics["champion"]
    challenger = metrics["challenger"]
    counts = metrics["counts"]
    if any(type(counts[key]) is not int or counts[key] < 0
           for key in ("challenger", "draw", "champion", "unresolved", "failed")):
        raise ValueError("invalid totals")
    results = f'{counts["challenger"]} W · {counts["draw"]} D · {counts["champion"]} L'
    return f"""
    <article>
      <div class="line">
        <div><small>{record["experiment_id"]}</small>
          <h2>{escape(challenger["identifier"])} <span>vs</span> {escape(champion["identifier"])}</h2></div>
        <div><b>{results}</b><br>{counts["unresolved"]} unresolved · {counts["failed"]} failed</div>
        <div>Challenger p95<br><b>{timing(challenger)}</b></div>
        <div>Champion p95<br><b>{timing(champion)}</b></div>
        <div>Cost<br><b>{usd(cost)}</b></div>
      </div>
      {scenarios(root, record, metrics)}
    </article>"""


def public_comparison(path):
    record = json.loads(path.read_text())
    records.check_pools(record, {"datasets": []}, "selection")
    gate = record["promotion_gate"]
    conditions = record["frozen_conditions"]
    if conditions["plan"]["seeds"] != VALIDATION[conditions["fixture_or_seed_source"]]:
        raise ValueError("wrong validation pool")
    if (path.stem != record["experiment_id"] or record["status"] != "completed"
            or gate["gate_version"] != "validation-only-v1" or gate["state"] != "diagnostic_only"
            or gate["snapshot"] != {"purpose": "selection"}
            or any(source["role"] != "familiar_evaluation" for source in record["data_sources"])):
        raise ValueError("not a public validation comparison")
    measurement, = record["measurements"]
    if measurement["measurement_id"] != "validation":
        raise ValueError("unknown measurement")
    return record, measurement


def render(roots):
    months = defaultdict(list)
    comparisons = {}
    champions = set()
    for root in dict.fromkeys(root.resolve() for root in roots):
        for path in sorted((root / "records").glob("*.json")):
            try:
                if path.resolve() != path or path.stem in comparisons:
                    continue
                record, measurement = public_comparison(path)
                metrics = measurement["raw_metrics"]
                date = datetime.fromisoformat(measurement["recorded_at"].replace("Z", "+00:00"))
                month = date.astimezone(timezone.utc).strftime("%Y-%m")
                value = metrics.get("incremental_usd")
                cost = (Decimal(str(value)) if type(value) in (int, float)
                        and math.isfinite(value) and value >= 0 else None)
                comparisons[path.stem] = comparison(root, record, metrics, cost)
                champions.add(escape(metrics["champion"]["identifier"]))
                months[month].append(cost)
            except BAD_INPUT:
                # Never echo validation errors or paths from restricted records.
                continue
    style = Path(__file__).with_suffix(".css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Arena research</title><style>{style}</style></head><body>
    <header><small>Hex strategy / Local validation</small>
      <h1>Arena research</h1>
      <p>Completed public comparisons only. Results use the Challenger’s perspective.
      Ratings and confidence intervals are unavailable.</p>
    </header>
    <section>
      <div>Recorded champion<br><b>{", ".join(sorted(champions)) or UNKNOWN}</b></div>
      <div>Comparisons<br><b>{len(comparisons)}</b></div>
      <div>Monthly spend in USD{budget(months)}</div>
    </section>
    <p>Based on the records shown, by UTC completion month against a USD {MONTHLY_LIMIT} ceiling.
       Excludes other spending. Decision times show the 95th percentile.</p>
    <main>{"".join(comparisons.values()) or "<p>No public comparisons</p>"}</main>
    </body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path, nargs="+")
    args = parser.parse_args()
    print(render(args.catalog))
