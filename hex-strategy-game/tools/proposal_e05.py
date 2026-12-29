"""Read-only E05 diagnostics for verified private development pairs."""
from proposal_comparison import team_digest


def cycles(history):
    """Non-overlapping runs of >=3 identical joint orders or >=3 two-turn loops."""
    keys = [tuple(team_digest(row[s + "_actions"]) for s in ("terran", "zerg")) for row in history]
    runs = []
    i = 0
    while i < len(keys):
        for period in (1, 2):
            end = i + period
            while end < len(keys) and keys[end] == keys[end - period]:
                end += 1
            if end - i >= 3 * period:
                runs.append(dict(start=i+1, end=end, period=period))
                i = end
                break
        else:
            i += 1
    return runs


def report(pair):
    """Summarize a replay-verified pair. Caps earn zero in the conservative score."""
    from math import ceil
    left, right = pair["games"]
    if [g["challenger_group"] for g in (left, right)] != ["terran", "zerg"]:
        raise ValueError("missing faction swap")
    timings = []
    outcomes = {}
    points = caps = inserted = selected = changed = displaced = 0
    for game in (left, right):
        side = game["challenger_group"]
        cap = game["status"] == "turn_limit"
        winner = game["winner_group"]
        caps += cap
        if not cap:
            points += 0.5 if not winner else int(winner == side)
        outcomes[side] = dict(winner=winner, reason=game["termination_reason"],
                              turns=len(game["history"]), cycles=cycles(game["history"]))
        for row in game["history"]:
            timings.append(row["decision_times_ms"][side])
            displaced += row["displaced_win"]
            if pair["slot"] != "disabled":
                submitted = team_digest(row[side + "_actions"])
                inserted += row["learned"]["replaced"]
                selected += submitted == team_digest(row["learned"]["actions"])
                changed += submitted != team_digest(row["control"]["actions"])
    return dict(slot=pair["slot"], outcomes=outcomes, interception=left["interception"],
                caps=caps, score=points/(2-caps) if caps < 2 else None, cap_as_loss=points/2,
                decisions=len(timings), inserted=inserted, selected=selected,
                changed=changed, displaced_wins=displaced, p95_ms=sorted(timings)[ceil(.95*len(timings))-1])
