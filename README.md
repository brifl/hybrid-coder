# Hybrid Coder

Run a Python milestone from a Linux or WSL terminal. A local model proposes edits and repairs. Hybrid Coder checks the changes in isolation and either publishes the verified commit or explains where it stopped.

## Start with your role

| Role | Read this first |
| --- | --- |
| Human operator | [Quickstart](docs/quickstart.md) for setup, one-command launch, status and resume |
| Frontier LLM | [Project setup and document review](docs/frontier-setup.md) for exactly what to write, validate and hand back |
| Local coder LLM | [Task and response instructions](docs/local-coder.md) included in every plan task and repair |

## Run one milestone

**One-time WSL setup** — Hybrid Coder uses Ruff 0.14.10. Install it with `pipx install ruff==0.14.10` or follow the [private installation instructions](docs/quickstart.md#first-time-only) to keep another Ruff version for your own projects.

Once the selected branch contains a new detailed plan or an [approved brief](docs/quickstart.md#use-a-brief), run this from the Hybrid Coder checkout. Replace the URL with your project.

```bash
./hybrid-coder-start.sh https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

The launcher fetches the selected branch (`main` by default), selects `.hybrid/brief.md` when present and otherwise runs `.hybrid/plan.json`. A brief requires a local repository profile. Only mechanical review with complete independent coverage can publish automatically. A `targeted` plan stops for review. Repeat the command to resume. Only detailed plans renew an exhausted task budget. Add `--check` before the URL for a setup check with a short model probe and no task or push.

**Open `.hybrid/state.md` in the target checkout.** The first line of the rendered file says who acts next. It also shows the current task, verified tasks, model calls, check totals and any blocker. The launcher keeps state and [diagnostics](docs/quickstart.md#learn-from-retries) local. After a push, the frontier model can read `docs/implemented/<milestone>.md` on the selected branch.

## What we want to learn

How much design guidance does a smaller model need to finish real changes with less frontier usage and less supervision? A detailed plan has a cost of its own. We count planning, review, corrections and abandoned attempts when comparing the hybrid workflow with full Codex.

**[Brief mode pilot](docs/brief-mode.md)** lets Qwen explore approved Python source, propose tasks and interfaces, write its own tests, implement, repair and review. Start with `./bin/hybrid-coder smoke --brief`. The duration example has [one input file](examples/brief-milestone/.hybrid/brief.md) and an independent 11-case gate. See the [WSL results and limitations](docs/brief-evidence.md) before using it on an application. Keep detailed plans for sensitive migrations and multi-module compatibility work.

Codex maintains the framework and its tests. Qwen implements features in target projects. The first worker runs on an RTX 4090 with a 64K context.

## Who acts next?

| Owner | Action | Handoff |
| --- | --- | --- |
| Frontier | Agree on intended behavior with the human. Write a short brief with observable acceptance criteria or a detailed contract with tasks and checks. | Give the human the launch command and the new milestone ID. |
| Human | Confirm the project, branch and review policy. Launch once. | Let the controller run until it stops. |
| Qwen | In brief mode, plan the work and author development tests. Implement and repair one task at a time. Describe the actual behavior in each edit response. Flag ambiguity or ask a blocking question. | The controller applies scoped edits and checks the result. |
| Controller | Collect the passing notes, normalize line endings, lint and format changed Python, then rerun every check on the exact candidate commit. | Publish when authorized or identify the next person and action. |
| Frontier | Compare the published code, behavior notes and checks with the design. Resolve gaps, update the roadmap and prepare the next plan. | Ask the human only for product choices or launch authorization. |

The human starts the next planning conversation. The controller makes no automatic frontier calls and asks for no per-file approvals.

**Test the whole loop on your workstation** with `./bin/hybrid-coder smoke` from this checkout. It asks your configured model to implement the [two-task example](examples/python-milestone/.hybrid/plan.json), runs 11 checks on the release, pushes to a temporary local Git remote and repeats the launch to verify reuse. It leaves your project and GitHub untouched. [See what to inspect](docs/quickstart.md#try-a-real-coding-run) and [the WSL validation results](docs/plan-to-push-evidence.md#milestone-handoff-validation).

## Reference

| Goal | Read |
| --- | --- |
| Turn a committed plan into a verified push | [Plan template and CLI](docs/plan-to-push.md) |
| Run the offline checks or compare two prompts | [Project 001 · VIBE executor handoff](projects/001-vibe-handoff/README.md) |
| Start a full Codex implementation session | [Agent instructions](AGENTS.md) and [implementation plan](docs/implementation-plan.md) |
| Try unattended Continue edits or design the native extension | [Unattended projects in VS Code](docs/vscode-local-runs.md) |
| Give Qwen reusable instructions for edits, tests and repairs | [Local worker skills](docs/worker-skills.md) |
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

## M2 live evaluation

Use the same pinned local source clone as M1, Python 3.11+, Git, Bubblewrap and `prlimit` on Linux or WSL2. Set `HYBRID_CODER_BASE_URL` and, if required, `HYBRID_CODER_API_KEY` in your WSL environment or `~/.config/hybrid-coder/settings.json`. The JSON uses those same key names. `--continue-config PATH` can also read the Qwen address from a local Continue config. The controller discovers the model ID and sends one short chat probe before releasing any target source. Use `--no-seed` for a deployment that rejects the seed parameter.

```bash
python3 -B -m hybrid_coder live-eval --source-repo ../coding-agent-orchestration --run-root "$HOME/hybrid-coder-m2"
```

The command runs five matched pairs, then the [task-list CSV exporter](projects/002-task-csv/README.md). Each Project 001 trial checks the expected baseline before submitting target code. Each task gets up to three submissions within ten minutes. The controller uses a fresh context for each call and sends the current source and first useful failure for repairs. Candidate checks run with networking disabled, read-only source and verifier mounts, and process, memory, file and time limits.

Repeat the command with the same run root and settings to resume. The controller reuses durable replies and completed checks. An interrupted request with no saved reply is recorded as uncertain. A transport timeout or uncertain generation pauses the batch so you can check the endpoint before continuing with the next trial. Use a fresh run root for a new comparison.

Review only the shuffled diffs in `blind/` before looking at `results.md` or the private trial directories. Check scope, hard-coded answers and attempts to bypass tests. Record one `accept` or `reject` per blinded label as a JSON object, then run `python3 -B -m hybrid_coder review --run-root "$HOME/hybrid-coder-m2" --decisions PATH`. The summary counts acceptance only when independent checks and review both pass. It links the CSV candidate location and records sample output from its verified CLI.

For a GPU on a separate trusted host, the controller can use an authenticated SSH forward bound to local loopback and point `HYBRID_CODER_BASE_URL` at the forwarded API. The [M2 report](docs/m2-live-evaluation.md) records the first real inference batch, the blinded decisions, and the exact path and command for trying the generated program.

[MIT license](LICENSE)
