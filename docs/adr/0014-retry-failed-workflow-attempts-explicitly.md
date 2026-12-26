# Do not retry failed Workflow attempts initially

A planned Experiment whose Workflow attempt fails before producing measured evidence is invalidated as irrecoverably incomplete. The initial lifecycle does not retry it under the same Experiment ID, keeping retry orchestration outside this handoff and preserving a simple one-attempt-to-one-record audit trail.
