# How NeurOs runs a large request

The lead agent turns the owner's request into a project outcome and an acceptance checklist. The lead chooses the existing Paperclip project or registers a new one, creates a parent issue for the outcome, and splits it into work packages with clear inputs, outputs and dependencies. The owner resolves decisions that change scope or permissions.

Each child issue names the expected artifact, a deterministic check where applicable, and the person or agent responsible. Paperclip assigns ready work to an eligible agent and wakes it. Children that depend on an accepted result stay blocked behind its issue. Parallel work is scoped to independent artifacts or isolated workspaces.

The implementer submits the exact artifact reference and evidence through its issue. The independent reviewer reproduces the required checks and records acceptance or changes requested. A revision has its own artifact reference. Paperclip routes a change request back to the implementer. Review and retry attempts are bounded and unresolved blockers name the action needed.

The lead assembles the accepted artifacts in a parent completion note. It links the child issues, exact revisions or artifact IDs, integration checks, and any remaining limitations. The lead closes the parent only after its end-to-end acceptance criteria pass. Paperclip keeps ownership, status, dependencies and run evidence. Git keeps approved source and versioned operating instructions.

Recurring runs use the same approach. The project owns its routines, occurrence keys, checkpoints, and results. A run can resume from a verified project checkpoint without relying on chat history. The project remains open while individual delivery milestones and routine occurrences close.
