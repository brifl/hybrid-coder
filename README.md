# Hybrid Coder

A coding workflow for developers who want their GPU to finish routine projects while they work on something else. Start a bounded project once from VS Code. Qwen makes the approved changes, runs checks through a controller, repairs failures and returns a diff or a specific blocker. A frontier model can supply a plan or review when its judgment is worth the subscription usage.

**Status · Design and first experiment.** The [first project](projects/001-vibe-handoff/README.md) includes a reproducible offline test suite. The controller, model adapters and preview service are planned. No local model results have been recorded yet.

## What we want to learn

How much design guidance does a smaller model need to finish real changes with less frontier usage and less supervision? A detailed plan has a cost of its own. We count planning, review, corrections and abandoned attempts when comparing the hybrid workflow with full Codex.

**Building Hybrid Coder itself is a separate job.** Use full Codex with **GPT-6.2 Astra at Extra High** for the system, its tests and its evaluation infrastructure. The first worker is Qwen4-35B-A3B-GGUF, already serving a 64K context on an RTX 4090.

## A coding session

1. **Describe the feature.** Agree on visible behavior, constraints and the conditions for stopping. Authorize a bounded run.
2. **Select a plan or project profile.** For routine work, supply a goal within a saved scope and check profile. For a design-heavy feature, the frontier model can prepare the interfaces, examples and acceptance criteria in one exchange.
3. **Run locally.** A Python controller gives Qwen one task and the relevant code. It applies scoped edits, runs fixed checks, returns concise failures for repair and advances through approved work. Work survives an editor restart.
4. **Inspect the result.** The controller sends one notification at a review boundary, blocker or completion. The reviewer gets a commit, diff, verified outcomes and, for deployable work, a preview tied to that commit.
5. **Decide.** The developer opens the aggregate diff and any preview, resolves product decisions and can request a targeted frontier review.

For a routine local job, the design targets one start, zero per-file confirmations and zero automatic frontier calls. The first experiment measures how much extra guidance helps Qwen.

## Start here

| Goal | Read |
| --- | --- |
| Run the offline checks or compare two prompts | [Project 001 · VIBE executor handoff](projects/001-vibe-handoff/README.md) |
| Start a full Codex implementation session | [Agent instructions](AGENTS.md) and [implementation plan](docs/implementation-plan.md) |
| Try unattended Continue edits or design the native extension | [Unattended projects in VS Code](docs/vscode-local-runs.md) |
| Give Qwen reusable instructions for edits, tests and repairs | [Local worker skills](docs/worker-skills.md) |
| Understand component boundaries, VS Code, the GPU and the Pi | [Architecture](docs/architecture.md) |
| Design a task, handle failures and judge completion | [Work contract](docs/work-contract.md) |
| Use a subscription within its limits | [Frontier access and cost controls](docs/frontier-access.md) |

## First result

In the pinned VIBE runner, a diagnostic on standard error can replace the executor's report. An offline check reproduced this with two valid reports. The original runner passed its eight existing tests and five of ten proposed checks. A temporary reference change passed all eighteen. That establishes a useful test target. The comparison between ordinary and guided Qwen runs is still open.

[MIT license](LICENSE)
