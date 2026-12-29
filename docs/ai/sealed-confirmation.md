# Evaluator procedure for Sentinel #127

**Attempt complete.** See the [aggregate results](sealed-results.md). The procedure below records the approved design. Do not repeat the run.

Keep the registry, seeds, claim, approvals, raw traces, logs, printed digests and review files private. Use one supervised Mac, AC power, Godot 4.6 stable on PATH, Python 3.11 and the clean approved checkout after project import. Never initialize a second directory to bypass a blocked or interrupted attempt. The CLI cannot authenticate a human, prove historical completeness or approve its own implementation.

## Before drawing

Obtain independent review of the adapter, sample design, historical screen, source equivalence, all private exclusions and retirement history. Verify that the public reservations cover all exposed work. The runner excludes known datasets plus historical validation, training, Track A, all 16 public #158 probes, the 64 development fixtures and synthetic starts 101 through 106. Add any additional nonoverlapping reservations to the private registry before freezing. Check geometry separately. Seed exclusions alone do not establish independence.

### Independent design review

The reviewer endorses the three open-board layouts in [economy transfer](economy-transfer.md) for one attempt. Central resources concentrate competition, flanks split it and asymmetric expansion changes access distances. Crossing these layouts with empty or immediately spendable stores tests extraction and production under different pressures. Mirroring controls for faction assignment. Shared templates, open terrain, one observation per cell and elimination-only rules limit inference. The design cannot establish Command safety or support automatic promotion.

Freeze six independently generated openings, one each for central, flanks and expansion crossed with zero and three people. Both factions per opening, 12 games total. This is the smallest balanced design. It has no replication within a stratum. Compact Command validation supplies no economy-stratum estimates. Assume exchangeable pair outcomes across the six cells for sensitivity analysis only.

The sample review simulated 20,000 six-pair samples per scenario with NumPy default_rng(127), in table order. Each draw samples one historical Sentinel mirrored pair with replacement. The mixed scenario chooses uniformly among the 32 opening/opponent combinations. Predictive fire stresses resolution. The review retained unresolved outcomes. For each sample resolving at least 10 games the review used the gate's 10,000 whole-opening resamples (Python Random(125), percentile ranks 250 and 9750). Width is the median full 95% interval width in percentage points among those samples. The last probability includes resolution, score ≥55% and lower endpoint >50%, before safeguards.

| Validation proxy | Resolution ≥80% | Score ≥55% | Both | All statistical criteria | Width |
|---|---:|---:|---:|---:|---:|
| Balanced direct | 100% | 99.2% | 99.2% | 85.3% | 33.3 |
| Mixed opponents | 98.7% | 93.2% | 91.9% | 55.6% | 36.4 |
| Predictive fire | 59.9% | 98.2% | 58.1% | 45.3% | 35.5 |

These conditional illustrations cannot forecast full-game outcomes. Direct validation had only eight pairs, every one at least a split. This can badly overstate precision and success. At three unresolved games the sample is inconclusive. No extension, substitution or retry.

At 60 turns × 12 games there are at most 720 decisions per policy. The review used the full #158 Sentinel and Balanced control timing summaries across opponents. Their per-decision p95 times (1206.271 + 53.355 ms) give about 907 s of planning. Their observed maxima (2056.186 + 69.336 ms) give about 1,530 s. The adapter replays recorded orders on the board without a second live planning pass. Startup, simulation, board replay and audit need separate time within the 3,600 s cap.

A hypothetical second full planning pass would bring those estimates to 1,814 and 3,061 s, leaving about 539 s in the latter case for other work. This is a conservative sensitivity check only. Neither estimate bounds runtime. Two five-second decisions per turn permit 7,200 s in one pass alone. Enforce the remaining wall clock independently including verification. Plan for an incomplete result and preserve partial evidence.

### Custody and sample preparation

Run only the following initialization command on confirmed **first use** with no prior private exclusions or ledger. The directory must be absent, outside the checkout and under permanent private evaluator control. Never reset or rotate it. Existing custodians should retain the original directory. These commands confer no permission.

```sh
tool=hex-strategy-game/tools/sealed_confirmation.py
umask 077
python3.11 -B "$tool" init "$ROOT" --first-pool-no-private-exclusions
```

This creates custody.json, consumed.sqlite and registry.json. The registry holds datasets and retired arrays as in the [gate](full-game-gate.md). Public known_datasets.json is loaded automatically. Only after clearance and sample approval, freeze once.

```sh
python3.11 -B "$tool" freeze "$ROOT" --openings 6 --seconds 3600
```

Freeze draws random integer identifiers in balanced strata and registers the sealed pool. It saves planned.json without generating boards or making a claim. Preserve freeze-started even if interrupted. Review the printed version and conditions digest, planned record, policies, machine, rules and suite before requesting an exact external approval.

## External inputs

The independent evaluator supplies screen.json at the root. Include the following fields, signed review reference, original measured revision and evidence of equivalence to the reviewed execution revision. Keep #158 intact. Preserve the documented Command and specialist risks.

```json
{
  "signed_review_ref": "<private reference to signed independent review>",
  "measured_revision": "git:e5f3777ea3f0a096e679b439ae22c75bb8e0d1f5",
  "source_tree": "91b08b32cd6521cc22464d6d9d04b2d17fb7d270",
  "selection": "qualified",
  "specialist_review": "cleared",
  "code_revision": "git:<reviewed execution SHA>",
  "challenger": {"name": "vanguard_sentinel", "own": 4, "replies": 4}
}
```

The independent review of [#158](sentinel-screen.md) accepted the unchanged candidate for evaluation with residual risk. The review matched all five archive checksums and all eight inspected board hashes and found no normalized overlap with 321 excluded starts. The owner declared first use with no further private exclusions. Historical coverage cannot certify fresh openings. The conservative score rose 34.375 percentage points across eight groups with an interval including zero. Mixed Force resolved score fell 3.57 points. Predictive fire accounted for all three caps. Four new Command losses included three as Zerg. A single reversal took Zerg retreat-punish from 6/8 to 5/8. The reviewer accepted this risk for evaluation only. Retain all independent safeguards.

Independent comparison at integration base `434ffe1d8fa1f5304b514d1f8e3cb0e50ba86975` found identical `hex-strategy-game/src` trees at that revision and the measured revision above. Vanguard depth, strength and the Sentinel screen tools were also unchanged. Preflight resolves both Git trees again against the actual clean execution SHA, including after integration. Retain both commits locally. A missing reference or changed tree blocks the claim. Verify the signature and any dependencies outside the tree independently.

The owner supplies a separate owner.json at the root. Replace reviewed_screen with the entire independently supplied screen object. Require explicit approval of these exact values. Never infer approval from a successful freeze or a prior authorization.

```json
{
  "version": "full-game-v2",
  "conditions_sha256": "<approved frozen digest>",
  "claim_id": "<unique owner-approved private ID>",
  "suite": {"benchmark": "decisive_full_game", "arena_suite_version": 1, "map_profile": "economy_transfer_v1"},
  "reviewed_screen": {}
}
```

## One supervised attempt

```sh
python3.11 -B "$tool" preflight "$ROOT"
python3.11 -B "$tool" run "$ROOT"
python3.11 -B "$tool" report "$ROOT"
```

Preflight checks the installed suite, external inputs, claim availability and shared supervised-local admission without reserving or playing. Reconcile all daily work first. Run repeats preflight, reserves the experiment budget and consumes the claim before play. It polls resource admission during each pair and charges an interrupted pair as two games. A single clock covers preflight, probes, processes, verification and reporting. Stop pair work four seconds early to reserve two seconds for evidence and two for settlement. Stop on any error. Never retry, extend or replace missing assignments. Report reads only the archived verified rows, including caps. Its descriptive 95% interval uses the gate’s whole-opening resampling on verified groups even before safeguards. It is unavailable with no groups or a replicate with zero resolved games. The verdict remains blocked. It can use partial.json after a caught interruption. A hard crash may leave only raw evidence and an outstanding reservation requiring reconciliation. A missing report or settlement blocks assessment.

## Independent assessment

The original report deliberately withholds all safeguards. Inspect freeze.json, game rows, both seats, opening independence, information, legality, timing and replay evidence in the private conditions digest directory. Verify the report hash independently. The auditor writes audit.json there with report_sha256 (SHA-256 of exact report.json bytes) and safeguards (the [gate findings](full-game-gate.md) including conditions_sha256). Archive the supporting rationale separately. Missing findings must remain missing. Never manufacture a pass from outcomes or an owner's risk acceptance.

```sh
python3.11 -B "$tool" assess "$ROOT"
```

This checks the settlement and audited report digest and saves assessment.json separately. It launches no games. Even a pass requires human review. Keep Balanced as champion.
