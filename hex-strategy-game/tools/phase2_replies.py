"""Build a private input for phase2_replies.tscn after checking the archived pairs."""
from economy_transfer import SIDES
from phase2_data import verified


def prepare(train, held, reservation, *, evidence=None):
    """Only verified observations and the orders actually played enter the diagnostic."""
    training, holdout = verified(train, held, reservation, evidence=evidence)

    def events(traces):
        return [{side: dict(state=row[side]["state"], played=row[side]["played"])
                 for side in SIDES}
                for trace in traces for row in trace["history"]]

    return dict(train=events(training), held=events(holdout))
