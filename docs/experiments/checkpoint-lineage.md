# Checkpoint lineage and retention

Every Experiment declares whether it trains from a fresh start or resumes from one exact retained parent checkpoint. Resumed training names the parent’s digest; a fresh start explicitly has no parent.

The agent creates a compact assessment for each completed checkpoint: retention status, parentage, measured results, diagnostic signals, suggested future use, and why it is retained or not. It may retain a non-promotion checkpoint when the evidence makes it a useful future training parent. Every promotion-eligible checkpoint is retained in durable external storage.

The repository stores the digest, location, and rationale in the Evidence manifest, not the model binary. A retained model that is no longer an active choice is marked archived, not deleted. The agent may reactivate it when new evidence makes it useful and records why. A newer checkpoint can supersede an earlier one for a specific purpose without erasing the earlier checkpoint’s history.
