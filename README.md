# Hybrid Coder

A coding workflow for one developer, a frontier model and a local GPU. The developer describes a feature once. The frontier model turns it into small, testable changes. A local model implements them, runs checks through a controller and brings back a working preview or a specific blocker.

**Status · Design and first experiment.** The [first project](projects/001-vibe-handoff/README.md) includes a reproducible offline test suite. The controller, model adapters and preview service are planned. No local model results have been recorded yet.

## What we want to learn

How much design guidance does a smaller model need to finish real changes with less frontier usage and less supervision? A detailed plan has a cost of its own. We count planning, review, corrections and abandoned attempts when comparing the hybrid workflow with full Codex.

**Building Hybrid Coder itself is a separate job.** Use full Codex with **GPT-6.2 Astra at Extra High** for the system, its tests and its evaluation infrastructure. Qwen4-35B-A3B is the first worker under evaluation in disposable copies of target projects.

## A coding session

1. **Describe the feature.** Agree on visible behavior, constraints and the conditions for stopping. Authorize a bounded run.
2. **Publish a plan.** The frontier model pins a repository revision, defines interfaces and examples, and supplies independent acceptance checks. One review checkpoint can contain several implementation tasks.
3. **Run locally.** A Python controller gives Qwen one task and the relevant code. It applies scoped edits, runs fixed checks, and returns concise failures for repair. Work survives an editor restart.
4. **Inspect the result.** The controller sends one notification at a review boundary, blocker or completion. The reviewer gets a commit, diff, verified outcomes and, for deployable work, a preview tied to that commit.
5. **Decide.** The frontier model can request targeted corrections inside the approved scope. The developer resolves product decisions and controls release.

The design target is one planning exchange and one review per feature, with routine debugging on the GPU. The first experiment measures whether this is practical.

## Start here

| Goal | Read |
| --- | --- |
| Run the offline checks or compare two prompts | [Project 001 · VIBE executor handoff](projects/001-vibe-handoff/README.md) |
| Start a full Codex implementation session | [Agent instructions](AGENTS.md) and [implementation plan](docs/implementation-plan.md) |
| Understand component boundaries, VS Code, the GPU and the Pi | [Architecture](docs/architecture.md) |
| Design a task, handle failures and judge completion | [Work contract](docs/work-contract.md) |
| Use a subscription within its limits | [Frontier access and cost controls](docs/frontier-access.md) |

## First result

In the pinned VIBE runner, a diagnostic on standard error can replace the executor's report. An offline check reproduced this with two valid reports. The original runner passed its eight existing tests and five of ten proposed checks. A temporary reference change passed all eighteen. That establishes a useful test target. The comparison between ordinary and guided Qwen runs is still open.

[MIT license](LICENSE)
