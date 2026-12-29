"""Private V2.2A imitation corpus. Rebuild from retained evidence before fitting."""
from copy import deepcopy

from full_game_dev import digest
from spatial_observation import project
from tactical_openings import opening
from tactical_audit import audit_generation, decision_id


class _Corpus:
    def __init__(self, manifest, examples):
        self._manifest = manifest
        self._examples = examples

    @property
    def manifest(self):
        return deepcopy(self._manifest)

    @property
    def sha256(self):
        return digest(self._manifest)

    def rows(self, split="train", limit=None):
        """Request the same prefix for all arms, e.g. 178, 1000, 5000, 20000."""
        if split not in self._manifest["splits"]:
            raise ValueError("unknown split")
        keys = self._manifest["splits"][split]
        if limit is not None and (type(limit) is not int or not 0 < limit <= len(keys)):
            raise ValueError("requested distinct count unavailable")
        return deepcopy([self._examples[key] for key in keys[:limit]])


def build_corpus(pairs, plan_path, godot, log, *, reservation, splits, checkpoint=None,
                 remaining_seconds=30, expected_sha256=None):
    """Partition reserved training openings by seed into train and internal holdout.

    Supply the same bundle/folder pairs as audit_generation. Pin expected_sha256
    to the first build's sha256 for all subsequent arms. Only pass state,
    inputs, turn and same-seat history to inference. Source and labels retain
    private teacher settings and supervision for offline use.
    """
    pairs = list(pairs)
    seeds = {pair["training_export"]["seed"] for pair, _ in pairs}
    if splits.keys() != seeds or set(splits.values()) - {"train", "holdout"}:
        raise ValueError("require one train or holdout split per registered seed")
    groups = {}
    for seed in sorted(seeds):
        family = reservation.require("training", opening(seed)["initial"])
        groups[family] = splits[seed]

    audit = audit_generation(pairs, plan_path, godot, log, checkpoint=checkpoint,
                             remaining_seconds=remaining_seconds)
    multiplicities = {}
    examples = {}
    ids = {"train": [], "holdout": []}
    contexts = {}
    for pair in audit.pairs:
        split = splits[pair["training_export"]["seed"]]
        histories = {}
        for row in pair["rows"]:
            source = row["source"]
            turn = source["turn"]
            project(row["state"], row["inputs"], turn)
            history = histories.setdefault((source["game_id"], source["perspective_group"]), [])
            context = digest([row["state"], row["inputs"]])
            if contexts.setdefault(context, split) != split:
                raise ValueError("repeated position across splits")
            key = decision_id(row)
            if key is not None:
                multiplicities[key] = multiplicities.get(key, 0) + 1
            if key is not None and key not in examples:
                examples[key] = dict(row, row_id=key, turn=turn, history=history.copy())
                ids[split].append(key)
            history.append(dict(state=row["state"], inputs=row["inputs"], turn=turn))
    manifest = dict(audit.report, format="tactical_corpus_v1", splits=ids, groups=groups,
                    multiplicities=multiplicities,
                    deduplication="first by seed and replay order per state, inputs and selected team")
    corpus = _Corpus(manifest, examples)
    if expected_sha256 is not None and corpus.sha256 != expected_sha256:
        raise ValueError("frozen corpus or split digest mismatch")
    return corpus
