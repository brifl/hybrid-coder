# Hybrid Coder

A coding workflow for one developer, a frontier model and a local GPU. The developer describes a feature once. The frontier model turns it into small, testable changes. A local model implements them, runs checks through a controller and brings back a working preview or a specific blocker.

**Status · M1 offline controller.** The [first project](projects/001-vibe-handoff/README.md) runs end to end with scripted worker responses and an independent verifier. Live worker trials and preview service are later milestones.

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

## M1 offline demo

From the Hybrid Coder checkout in Linux or WSL2, use Python 3.11+, Git and `unshare` with user and network namespace support. The command below uses a sibling local clone of `brifl/coding-agent-orchestration` containing commit `1a68f8fcaaf5a322a899e43cf3d85f4690a2a455`. Set `source_repo` to its path if the clone is elsewhere. Once that commit is available, the demo runs offline.

```bash
source_repo="$(realpath ../coding-agent-orchestration)"
run_root="$(mktemp -d)"
unshare -Urn python3 -B -m hybrid_coder demo --source-repo "$source_repo" --run-root "$run_root"
```

Observed on WSL2 with Python 3.12.3 using scripted controls.

| Case | Original checks | Contract checks | Outcome |
| --- | ---: | ---: | --- |
| Pinned baseline | 8/8 | 5/10 | Expected baseline failures |
| Scripted repair, ordinary prompt | 8/8 | 10/10 | `IN_REVIEW` |
| Malformed reply, out-of-scope edit, worker blocker | — | — | `BLOCKED`, candidate unchanged in each trial |
| Interrupted scripted repair, guided prompt | 8/8 | 10/10 | `IN_REVIEW` after retrying only the interrupted contract suite |

The recovery trial used one scripted submission. It reused both baseline receipts and the completed candidate original-suite receipt. Repeating the verified trial reused all receipts. Both prompt conditions used identical source bytes.

Each trial directory contains `report.md`, `record.sqlite3`, the prompt and the disposable base. A published candidate includes `candidate.diff`. For a single trial, run `python3 -B -m hybrid_coder run --help`. Repeat the same `run` command with the same run directory and inputs to resume. Use a fresh directory for a deliberate repeat. `IN_REVIEW` means the scripted candidate passed the required checks and awaits independent review.

[MIT license](LICENSE)
