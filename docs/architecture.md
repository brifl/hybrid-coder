# Architecture

[Overview](../README.md) · [Work contract](work-contract.md) · [Implementation plan](implementation-plan.md)

## Design decision

Keep the scheduling, file access, test execution and bookkeeping in ordinary Python. Spend frontier reasoning on choices that affect several files or determine what correctness means. Give the local model a small problem with enough context to implement it and diagnose a failing check.

A **task** is the unit handed to Qwen. A **checkpoint** is the unit a reviewer can evaluate as a useful behavior. Several tasks can share one checkpoint. A frontier call per task would make a small task size expensive.

```mermaid
flowchart TD
    H["Developer"] -->|Routine project| C["Local Python controller"]
    H -->|Design help on request| F["Frontier adviser"]
    F -->|Plan and acceptance checks| G["GitHub"]
    G -->|Approved revision| C
    C -->|Task and source| Q["Qwen on the RTX 4090"]
    Q -->|Proposed edits| C
    C -->|Candidate snapshot| T["Isolated test process"]
    T -->|Observed results| C
    C -->|Authorized preview| P["Raspberry Pi 5"]
    P -->|Health and build identity| C
    C -->|Requested review| F
    C -->|Checkpoint or blocker| H
```

The diagram describes the intended steady state. The first experiment runs from local files without a GitHub write, frontier account, notification service or Pi.

## Component boundaries

| Component | Responsibility | Boundary |
| --- | --- | --- |
| Developer and adviser | Agree on behavior, interfaces, exclusions, protected checks and decisions to escalate | The adviser can publish a plan when instructed. A plan by itself cannot launch work. |
| Controller | Validate authorization, select tasks, prepare context, apply edits, run checks and retain evidence | Owns the job state. Trusted code and policy live outside the candidate workspace. |
| Local model | Propose implementations, write ordinary tests, request allowed checks and diagnose failures | Receives source excerpts and short diagnostics. It never holds Git, deployment or frontier credentials. |
| Verifier | Materialize a candidate and execute approved check profiles | Succeeds only when all required checks ran against the right inputs. Reports failing, skipped and interrupted checks distinctly. |
| Publisher | Export the verified diff, open an authorized review, notify the developer and stage a preview | Separate permissions for target branch, preview and release. No automatic merge in the initial design. |

## Workstation

Run the Python controller in Linux or WSL2. A VS Code task can launch it, and a small TypeScript workspace extension can expose progress, resume and native diff review. The controller owns the background worker. Continue's CLI also provides a headless route for a standalone trial. [VS Code workflow and interface](vscode-local-runs.md)

The reference deployment already serves Qwen4-35B-A3B-GGUF with a 64K context on an RTX 4090. Connect using its configured OpenAI-compatible base URL and served model ID. Keep deployment-specific connection details in user-local configuration. Start with one active generation. Record model revision, quantization, server version, context limit, decoding settings, latency, peak VRAM and host offload when available. Measure a representative edit and repair at the intended context length.

[Qwen's model card](https://huggingface.co/Qwen/Qwen4-35B-A3B) distinguishes active parameters from total weights. The [vLLM serving recipe](https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B) lists 39.7 GB of GPU weights for its FP8 setup, beyond a 24 GB card. Use a working quantized or offloaded deployment and measure it. The [llama.cpp GGUF build](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF) documents lazy loading of its embedding table. Neither backend nor a particular context size is a prerequisite for the offline pilot.

Prefer a small request and response interface over a server-specific agent framework. Where available, [schema-constrained generation](https://docs.vllm.ai/en/stable/features/structured_outputs/) can reduce formatting failures. The controller must still check paths, edit anchors and behavior. Keep a smaller known-good model as a comparison if the larger deployment spends too long paging or retrying.

## Repository exchange

Keep stable conventions in `AGENTS.md`, the active definition in one versioned task file, and the latest review tied to a specific candidate commit. Keep historical revisions in Git. Keep attempts, logs, raw model replies and credentials outside the repo. A sanitized report should let a new reviewer resume without the original chat.

Start runs with an explicit local action. Later, a local service can poll a dedicated, authorized dispatch reference. Verify the initiating identity and exact revision against local permission before starting. A public issue, untrusted fork, ordinary commit or model-generated message cannot spend the developer's allowance. Do not expose a workstation runner to arbitrary pull requests. See [GitHub's runner security guidance](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners).

### Reusing VIBE

The public [runner at 1a68f8f](https://github.com/brifl/coding-agent-orchestration/blob/1a68f8fcaaf5a322a899e43cf3d85f4690a2a455/.codex/skills/vibe-run/scripts/vibe_run.py#L150-L193) already accepts an executor and supplies a decision through `VIBE_DECISION_JSON`. Its [dispatcher](https://github.com/brifl/coding-agent-orchestration/blob/1a68f8fcaaf5a322a899e43cf3d85f4690a2a455/tools/agentctl.py#L4128-L4184) provides `next` and `loop-result`. Inspect the actual installed revision before using features such as `brief` or `check`. They are absent from this pinned parser.

A future VIBE adapter can consume one authorized implementation decision and translate verified results into the installed protocol. Keep raw logs out of the result channel. Set a positive loop bound and stop when approved work ends, even if the upstream workflow offers to design more work. When VIBE owns a project's checkpoints, the adapter maps them into jobs. It must not maintain a second competing backlog. Project 001 uses VIBE as a test target only.

## Execution and delivery

A worktree separates edits. Executing its code still requires isolation. Supply a clean copy to an unprivileged disposable test environment with fixed resources, a timeout, no credentials, no host Docker socket and [no default network access](https://docs.docker.com/engine/network/drivers/none/). Use prebuilt dependencies. Treat build hooks and tests as executable code. Use stronger VM isolation for hostile inputs.

For deployable projects, assume a Raspberry Pi 5 with 8 GB RAM and a 64-bit OS. Build for [Linux ARM64](https://docs.docker.com/build/building/multi-platform/), bind the image digest to the tested commit and let a limited preview service pull it. Use private access, synthetic data and one active preview initially. Verify the reported commit and a real user action on the Pi. A failed check keeps the previous healthy preview and records the failure. Make release a separate authorization.

Send one deduplicated event per checkpoint, blocker or completion through a desktop notification first. An authenticated push service can follow. Include an identifier, a summary, a private diff or preview link, and any decision needed. Keep source and raw logs out of the message. A notification failure retries delivery only.
