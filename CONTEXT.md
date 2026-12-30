# Hex Strategy Game AI

The game’s AI context covers reproducible tactical decision making and how candidate AI variants are evaluated before they become the default opponent.

## Language

**Competitive opponent**:
The opponent that maximizes its chance of winning under the same rules and information limits as a human player. Its first strength milestone is parity with experienced players.
_Avoid_: default opponent, hardest personality

**Opponent league**:
A population of opponents retained to expose different weaknesses in a **Challenger AI**. It includes the **Handwritten evaluator** paired with search, earlier opponents, specialists and opponents trained to exploit the strongest known strategy.
_Avoid_: latest self-play opponent

**Opponent model**:
An estimate of which orders an opponent is likely to choose, informed by observable play. Match-specific tendencies reset at the start of each game.
_Avoid_: knowledge of submitted orders

**Position value**:
The expected points a side will earn from a position given what it can observe. A win earns one point, a draw half and a loss zero.
_Avoid_: move likelihood

**Public enemy roster**:
The opposing units the rules explicitly disclose to a player before contact. A listed unit’s starting hex is public only if the rules disclose that hex too.
_Avoid_: actual enemy deployment

**Enemy track**:
The possible locations of an unseen opposing unit known through a sighting or the **Public enemy roster**. A track leaves the unit’s survival and exact position uncertain.
_Avoid_: confirmed occupant

**Mixed strategy**:
A probability distribution over coordinated plans chosen to limit how effectively an opponent can exploit predictable play.
_Avoid_: random mistakes, training exploration

**Original benchmark opponent**:
The frozen pre-improvement opponent retained for historical comparison on compatible rules. The current champion may change after a **Promotion decision**.
_Avoid_: current default, latest champion

**Sealed evaluation**:
Unseen scenarios reserved for independent confirmation of a frozen **Challenger AI**. When detailed results inform development, those scenarios become development cases and fresh scenarios take their place.
_Avoid_: validation set, familiar regression suite

**Match score**:
The average points earned across **Resolved games**, with one point per win, half per draw and zero per loss. Report unresolved games separately.
_Avoid_: win rate

**AI win rate against the creator**:
The share of all games in a completed creator test that the AI wins outright. Draws and unresolved games count toward the series total and earn no wins.
_Avoid_: **Match score**

**Training generation**:
One cycle in which a **Challenger AI** collects fresh training games, learns from experience and produces checkpoints for comparison. An epoch is one pass through a training dataset within that cycle.
_Avoid_: epoch, roadmap milestone

**Tactical generalization**:
The ability to play well on unfamiliar maps, formations and army compositions under unchanged rules without further training.

**Zero-shot strength**:
Playing strength under changed rules before any additional training. The opponent can use the new rules when planning its orders.

**Recovery time**:
The elapsed time after a balance change until the opponent reaches an agreed playing strength under the changed rules.
_Avoid_: turn time, adaptation to a player

**Training teacher**:
An offline planner that can use additional computation and hidden state to evaluate play. Its privileged observations are unavailable to the **Competitive opponent**.

**Human strength milestones**:
Competent means consistently beating beginners. Competitive means playing at parity with experienced players, Expert means consistently beating them, and Superhuman means demonstrably surpassing the strongest available humans across unfamiliar situations.
_Avoid_: difficulty settings, bot ratings

**Human demonstration**:
A human game or decision the player explicitly designates for training.
_Avoid_: all human playtests

**Human diagnostic game**:
A recorded human game reserved for investigating mistakes and exploits, excluded from training and independent evaluation.
_Avoid_: fresh test game

**Human holdout**:
A set of untouched human games reserved for independent evaluation of a frozen opponent. Once inspected for development, a game becomes a **Human diagnostic game** and stays excluded from training.
_Avoid_: training sample, practice game

**Handwritten evaluator**:
The current default evaluator that assigns a value to a simulated game state using authored game knowledge.
_Avoid_: baseline AI, old AI

**Challenger AI**:
An experimental decision-making variant evaluated against the current champion before it can become the default opponent.
_Avoid_: new AI, replacement AI

### Challenger stages

**Experimental**:
A **Challenger AI** whose hypothesis has been implemented and tested.

**Promising**:
A **Challenger AI** with a measured gain on development scenarios.

**Validated**:
A **Challenger AI** whose improvement survives independent scenarios and regression checks.

**Promotion-ready**:
A frozen **Challenger AI** with **Promotion-eligible evidence** awaiting a human **Promotion decision**.

### Evaluation and promotion

**Matched pair**:
Two Arena games from the same generated situation with the factions swapped, used together to control for faction advantage.
_Avoid_: rematch, duplicate game

**Promotion gate**:
The evidence required for a **Challenger AI** to receive a **Promotion decision**. It covers statistically supported gains against the current champion, transfer to unfamiliar maps, prior tactical skills, league performance, latency and fairness.
_Avoid_: success metric, launch bar

**Promotion decision**:
The human decision to make a Challenger AI the default opponent after reviewing promotion-eligible evidence. When an Experiment agent finds such evidence, it proactively opens a dedicated promotion review request. It may produce and assess that evidence but cannot make this decision.
_Avoid_: automated rollout, experiment conclusion

**Promotion review request**:
The dedicated repository review opened by the Experiment agent when it finds promotion-eligible evidence for one identified Challenger checkpoint. That checkpoint is retained in durable external storage. The request presents the completed Experiment record and Evidence manifest for a human Promotion decision; it is not an automatic promotion. An unanswered request remains pending without automatic reminders or escalation, and does not pause the Experiment agent’s further work on that Challenger. Evidence for a later revised checkpoint opens a new review rather than changing the earlier one.
_Avoid_: routine consolidation, automated rollout

**Promotion-eligible evidence**:
Evaluation evidence that satisfies every required fairness and integrity condition of the Promotion gate. Results that fail a condition remain useful diagnostics but cannot support promotion.
_Avoid_: valid result, benchmark result

**Experiment**:
A time-bounded evidence-producing comparison of one **Challenger AI** against specified reference opponents under one frozen code revision, rules version, benchmark, model architecture, and training configuration. It starts with a decision question. A change to any of those conditions starts a new Experiment record. It includes data generation, any training, and final evaluation; CI smoke tests, setup checks, and failed runs that produce no measured AI evidence are not Experiments.
_Avoid_: run, attempt

**Experiment record**:
The canonical versioned-JSON account of one complete Experiment’s hypothesis, controlled conditions, results, interpretation, and next decision, kept in the repository as the source of truth rather than in a database. Each Experiment has its own record; a separate catalog indexes the records. A record has an explicit lifecycle status—planned, in progress, completed, or invalidated—and includes the reason when invalidated. Temporary artifact-retrieval failures leave a record in progress for retry; a failed Workflow attempt with no measured evidence is irrecoverably incomplete and invalidates its record. Contradictory evidence invalidates its original planned record and is retained in a linked retrospective Backfill that records the actual conditions. Completed measurements are preserved as historical facts; later corrections are dated amendments. An Experiment agent creates the planned record before the run, automatically captures measured facts, then may analyze the linked artifacts and finalize the completed record without human approval. It can create and start a linked follow-up Experiment when its analysis justifies that next measurement. It contains the timeline of its meaningful internal training and evaluation cycles—including data volume, elapsed time, diagnostics, and interim result—rather than treating each cycle as a separate Experiment. Every data source is identified and labeled as self-play training, targeted human example, familiar evaluation, or unfamiliar evaluation, so evaluation data can be shown to be excluded from training. Its planned ID is passed into each measured GitHub Actions run. The record stores normalized decision-relevant facts, links to GitHub Actions artifacts when they exist, and identifies the code revision, model/checkpoint, checkpoint lineage, checkpoint assessment, checkpoint-retention rationale, configuration, seeds, rules version, execution hardware/workers, and decision-time budget used. It records both raw evaluation measures and the verdict against the contemporaneous Promotion gate. A compact Evidence manifest is committed beside it so its measured metrics and provenance outlive external artifacts. Human-readable views derive from it.
_Avoid_: summary, log

**Experiment agent**:
The agent that plans an Experiment, interprets measured evidence and finalizes the record. It works on isolated revisions within [approved limits](docs/experiments/agent-operations.md). The owner retains authority over rules, evaluation standards, playable changes and promotion.
_Avoid_: CI bot, recorder

**Experiment workspace**:
The isolated worktree and branch assigned to one Experiment agent’s code changes. The measured GitHub Actions run receives the workspace’s immutable commit SHA, so merges to main and work in other Experiment workspaces cannot change an in-flight Experiment’s code. If main advances, the agent may rebase its workspace and run a new linked confirmation Experiment on the rebased SHA.
_Avoid_: shared checkout, active branch

**Experiment completion notification**:
The event sent when a measured GitHub Actions run finishes, carrying the planned Experiment record ID and telling the Experiment agent to collect and analyze its evidence. Periodic batch scans are the fallback when this event is missed or its evidence cannot yet be retrieved.
_Avoid_: live dashboard, CI alert

**Workflow attempt**:
One GitHub Actions execution bound to a planned Experiment. In the initial lifecycle, a failed attempt with no measured evidence invalidates its record and is not retried.
_Avoid_: Experiment, rerun

**Untracked measured run**:
A GitHub Actions run that produces measured AI evidence without receiving a planned Experiment record ID. It is allowed to finish and is flagged for follow-up rather than being failed by the workflow. The Experiment agent creates a clearly marked retrospective Backfill record from the available evidence.
_Avoid_: failed experiment, ignored run

**Conclusive evidence**:
Evidence that the Experiment agent judges sufficient to answer an Experiment’s decision question, with its reasoning recorded in the completed record. It may support, reject, or leave the hypothesis unresolved; an unresolved result requires a specific next question rather than being treated as conclusive.
_Avoid_: good result, passing run

**Backfill**:
The retrospective capture of prior Experiment evidence in the Experiment record system. The Experiment agent creates a clearly marked Backfill record for an untracked measured run or for observed evidence that contradicts a planned record’s frozen conditions, identifying the absent or invalidated pre-run plan rather than treating the evidence as planned. It infers the likely decision question from the run’s inputs and artifacts and labels that question as an inference; if no credible inference is possible, it records the question as unknown. Any Backfill, including one with an unknown question, may seed a linked, properly planned follow-up Experiment when its measurements suggest a worthwhile next question. The initial Backfill is limited to neural-versus-Handwritten-evaluator Arena comparisons; supporting code changes appear only when they explain a measured result. It includes successful, unsuccessful, and inconclusive results, with the quality and completeness of each piece of evidence made explicit.
_Avoid_: cleanup, migration

**Result consolidation**:
The batched transfer of completed Experiment records from their GitHub Actions evidence into the repository’s canonical history. It need not happen immediately after a run; the referenced Action artifacts remain the immediate evidence source until consolidation.
_Avoid_: per-run PR, live sync

**Evidence manifest**:
The compact immutable repository copy of an Experiment’s measured metrics, provenance, artifact digests, and source links. It excludes bulky raw game traces and model checkpoints, but identifies the durable external location of a promotion-eligible checkpoint.
_Avoid_: raw archive, database row

**Retained checkpoint**:
An exact Challenger model checkpoint that the Experiment agent elects to store durably outside the repository because its evidence makes it useful as a future training parent or promotion candidate. Promotion-eligible checkpoints are retained. A retained checkpoint that is no longer an active choice is archived, not deleted. Its digest, storage location, and retention rationale are recorded in its Evidence manifest.
_Avoid_: build artifact, latest model

**Checkpoint assessment**:
The compact agent-produced account of a completed checkpoint’s retention status, parentage, measured results, diagnostic signals, and suggested future use. Its status clearly distinguishes retained active checkpoints from archived retained checkpoints. The Experiment agent may reactivate an archived checkpoint when new evidence makes it useful and records why. It explains whether the checkpoint is retained and, when relevant, whether a newer checkpoint supersedes it for a particular purpose without erasing the older checkpoint’s history.
_Avoid_: model note, checkpoint log

**Checkpoint lineage**:
The explicit parentage of an Experiment’s starting model. An Experiment either resumes from one identified retained checkpoint or trains from a fresh start; the choice and, when applicable, the parent checkpoint’s digest are recorded.
_Avoid_: latest run, model history

**Evidence quality**:
How directly an Experiment-record claim is supported: reproducible raw output, a recorded summary, or an inference from code or version history.
_Avoid_: confidence, proof

**Resolved game**:
An evaluation game that ends in a terminal win, loss, or draw. A game that reaches its turn cap without a terminal result is unresolved.
_Avoid_: completed game

**Micro Arena**:
The radius-one, pure-elimination fixture with two Marines against three Zerglings used for early training and tactical regression checks. Each unit starts on a separate cell.
_Avoid_: small arena, test map

### Turn resolution

**Turn result**:
The authoritative account of what happened when all sides’ submitted orders resolved, including the **Phase outcomes** and the resulting match state.
_Avoid_: animation, replay summary

**Submitted order**:
A side’s committed instruction for a unit. It remains part of the turn’s history even if the unit dies before it can act.
_Avoid_: executed action

**Executed action**:
An action a unit carried out, whether from a **Submitted order** or a triggered passive ability. An executed action can miss or leave its target unchanged.
_Avoid_: successful order

**Phase outcome**:
The combined changes from one resolution phase, including each affected unit’s starting and ending HP. A unit can take several **Hits** in the same phase without any one hit being the killing blow.
_Avoid_: animation step

**Hit**:
An attack’s damage to one target before combining simultaneous damage and healing and applying HP limits. Total damage from hits can exceed the HP a unit loses.
_Avoid_: HP loss

**Player view**:
The part of a **Turn result** a particular player was entitled to observe as events happened. Seeing a unit later does not reveal its earlier hidden actions.
_Avoid_: full turn result

**Match state**:
The authoritative position of a match at a given point, including units, resources, objective progress and the current turn.
_Avoid_: scene, board display

**Match outcome**:
The verdict under the match’s rules, including whether play continues, who won if anyone, and why play ended. Reaching a turn limit can leave a game unresolved.
_Avoid_: turn result

**Match instance**:
One playthrough from the opening position until play ends. Restarting creates a new match instance even when the players and room stay the same.
_Avoid_: lobby, room

**Committed turn**:
A turn whose result and history have been accepted together into the **Match state**. Accepting one side’s **Submitted orders** locks that side’s choice before the turn is committed.
_Avoid_: submitted turn
