# Original benchmark opponent · #107

The [frozen pair](original-opponent.json) preserves the handwritten Balanced
opponent used for the local human assessment. It plays handwritten Fast as
both Terran and Zerg. This checks reproduction only. The two passes reuse
one familiar opening (17539), excluded from training and sealed confirmation.
Keep the results separate from promotion measurements.

## Observed results

| Balanced faction | Fast faction | Winner | End | Balanced simulations | Fast simulations |
|---|---|---|---|---:|---:|
| Zerg | Terran | Fast | Turn 3 elimination | 30 | 10 |
| Terran | Zerg | Fast | Turn 5 elimination | 53 | 19 |

Both runs matched the frozen manifest after excluding elapsed time
(76.019 s and 74.543 s). Both trace files were byte-identical with SHA-256
`d6a93f704cae8616c4f182c69b32da3194dfd510fc8c565562e893af443f4f7d`.

These profiles deliberately use different work limits. Neither the two wins
nor the repeat establish a ranking between them.

## Revision and compatibility

The assessment commit `4550cd3e1121f97703af5c39ebc172fd3b029780` and the
observed GitHub main `b3e6a0843d1ef0393d9b38f1b0a0c723e1a2e4fd` diverged
from `e5b0deaf05daa8cf444b58f02e34c7252bfd6cc2` by 12 and 20 commits
respectively. The tracked origin/main still pointed at that common ancestor.
The Arena runner differs and remote main adds ReplayV1. Use the assessment
commit alone, with no local edits or remote changes mixed in. A clone must
contain this branch's ancestry to replay it.

As in the original Arena workflow, the rules version is the full Git SHA.
Treat absent or different rules as incompatible until separately reviewed,
even when the policy names match. Never relabel newer code with this SHA.
Keep changed rules in a separate comparison. The verifier also checks the
recorded configuration, seed, sides, outcomes and work. It trusts the runner's
revision metadata, so derive both identifiers from the detached checkout.

## Repeat from the repository root

Use Godot 4.6.stable.official.89cea1439 on PATH and Python 3. Run in a
fresh temporary worktree to keep editor imports and local changes out.

```sh
set -eu
tmp=$(mktemp -d)
git worktree add --detach "$tmp/original" 4550cd3e1121f97703af5c39ebc172fd3b029780
rev=$(git -C "$tmp/original" rev-parse HEAD)
project="$tmp/original/hex-strategy-game"
godot --headless --path "$project" --import
for run in a b; do
  godot --headless --path "$project" res://tools/ai_arena.tscn -- \
    --preset=fast --map-profile=compact_v1 --seed-base=1701 \
    --shard-index=2 --shard-count=8 \
    --champion-profile=balanced --challenger-profile=fast \
    --champion-evaluator=handwritten --challenger-evaluator=handwritten \
    --rules-version="$rev" --code-revision="$rev" --out="$tmp/$run"
done
python3 hex-strategy-game/tools/check_original_opponent.py \
  "$tmp/a/manifest.json" "$tmp/b/manifest.json"
cmp "$tmp/a/traces.jsonl" "$tmp/b/traces.jsonl"
echo "Traces and manifests in $tmp"
```

Timing varies by machine. The fast preset selects the opening list while
the two profiles specify the work limits. Each side considers eight actions
per unit, with four own plans and four replies for Balanced and two of each
for Fast. Both games share the opening, rotation and variation seed.
