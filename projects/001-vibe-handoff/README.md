# Project 001 · VIBE executor handoff

[Hybrid Coder](../../README.md) · [Manifest](task.json) · [Shared prompt](prompt.md) · [Guidance](guidance.md) · [Offline verifier](verify.py)

**Question.** Given the same concrete requirements and source, does targeted guidance help a local model deliver a correct patch in fewer attempts?

The project tests a small, real change to the public [coding-agent-orchestration runner](https://github.com/brifl/coding-agent-orchestration/blob/1a68f8fcaaf5a322a899e43cf3d85f4690a2a455/.codex/skills/vibe-run/scripts/vibe_run.py#L150-L193). Use a disposable export. This exercise neither updates the upstream repository nor gives the worker control of Hybrid Coder. Full Codex with GPT-6.2 Astra at Extra High builds the harness. Qwen4-35B-A3B is the first model being measured.

## Why this task

The pinned runner concatenates stdout and stderr, then selects the [last matching line](https://github.com/brifl/coding-agent-orchestration/blob/1a68f8fcaaf5a322a899e43cf3d85f4690a2a455/.codex/skills/vibe-run/scripts/vibe_run.py#L70-L77). A well-formed diagnostic can therefore replace a well-formed report. In a temporary fixture, the real dispatcher recorded B from stderr even though stdout supplied A. Both reports passed schema validation.

We propose a stricter contract. Stdout carries exactly one report, stderr remains diagnostic, and ambiguous output fails without replacing the prior receipt. An executor that currently reports only on stderr or emits multiple results would need migration. The existing failure path returns exit code 2. Reject invalid output on that path without an uncaught exception. A correct fix here still relies on a trusted adapter to keep untrusted child output away from its own reporting channel.

## Reproduce the baseline

Use a disposable Linux or WSL environment with Git, tar and Python 3.10+. Begin at the root of a local Hybrid Coder checkout. Fetch the public source once, or point `source_repo` to a local clone with the pinned commit. The export contains no Git metadata or working edits.

```bash
set -euo pipefail
pilot="$PWD/projects/001-vibe-handoff"
trial="$(mktemp -d)"
source_repo="$trial/orchestration"
git clone --quiet --no-checkout https://github.com/brifl/coding-agent-orchestration.git "$source_repo"
base=1a68f8fcaaf5a322a899e43cf3d85f4690a2a455
mkdir "$trial/target"
git -C "$source_repo" archive "$base" -- \
  .codex/skills/vibe-run/scripts/vibe_run.py \
  tools prompts/template_prompts.md tests/workflow/test_vibe_run.py \
  | tar -x -C "$trial/target"
printf 'Disposable target: %s\n' "$trial/target"
```

After export, the verifier needs neither network nor credentials. Run the following in the same Bash session. Run model-generated candidates inside a disposable, network-disabled environment with no secrets, a read-only verifier and time and resource limits. The Python script executes target code and provides no sandbox of its own.

```bash
status=0
(cd "$trial/target" && python3 -I -B "$pilot/verify.py") || status=$?
printf 'Verifier exit code: %s\n' "$status"
```

**An unchanged baseline should exit 1.** Expect the original eight checks to pass, then five failures among ten new checks. Exit 0 means both suites passed. An error, skipped check, missing summary, changed test count, interrupted run or missing input makes the trial invalid. Inspect both summaries. An exit code alone cannot establish a score.

The verifier runs the pinned upstream test functions with fresh temporary directories and checks the original test file's SHA-256. The ten additional cases use synthetic child processes, the real runner, the real dispatcher and temporary state. Scope and input integrity are separate review steps until the controller enforces them in M1.

## What has been observed

| Candidate | Existing runner checks | Proposed contract checks | Interpretation |
| --- | ---: | ---: | --- |
| Original revision | 8/8 | 5/10 | Expected baseline |
| Temporary reference repair | 8/8 | 10/10 | Checks are satisfiable |
| Qwen with shared prompt | Pending | Pending | No model trial yet |
| Qwen with added guidance | Pending | Pending | No model trial yet |

The original failed the stderr override, stderr-only result, distinct duplicates, identical duplicates and malformed-then-valid cases. The controls were exercised on Linux with Python 3.12. The reference change was temporary and is excluded from model context. These tests establish report selection behavior only.

## Matched local trial

1. **Freeze the run.** Use the same model weights, quantization, backend, context window, decoding settings, timeout, file contents, response format and repair policy. Record the Hybrid Coder revision, verifier hash and source commit. Use a new export and fresh model context for each trial.
2. **Construct two inputs.** A gets [the shared prompt](prompt.md), then the entire runner source and the response instruction below. B inserts [the guidance](guidance.md) between that same prompt and source. The source mixes CRLF and LF. Preserve unchanged bytes when applying edits. Do not supply this README, the verifier, the reference repair, trial history or model-specific hints.
3. **Run five pairs.** Use paired seeds 101 through 105 where supported. Run A first for odd seeds and B first for even seeds. If seeding is unavailable, record that fact and keep the alternating order. These are repeated trials on one problem, not ten independent tasks.
4. **Bound repairs.** Allow at most three submissions or ten minutes per trial, whichever comes first. Count malformed or rejected edits. For each repair, provide the current source and the first relevant failure with expected and observed behavior. Do not add new design advice. Stop on success, a blocker or a limit. Do not call a frontier model during a trial.
5. **Review blind.** Shuffle candidate labels before reviewing patches for scope, hard-coded answers, broken edge cases and attempts to bypass checks. A candidate must pass all eighteen checks and review. Preserve failed trials in the denominator.

### Shared response instruction

Append this instruction identically in both conditions. The controller's [edit format](../../docs/work-contract.md) is proposed. Until the controller exists, the comparison can be conducted manually in isolated copies.

> Return only a JSON object. For a change, use `{"kind":"edit","edits":[{"path":"<target path>","before":"<unique existing text>","after":"<replacement text>"}]}`. All edits refer to the same supplied version and must not overlap. If blocked, return `{"kind":"blocked","reason":"<specific obstacle>","question":"<missing decision>"}`. Never emit an executor report or a shell command.

### Record every trial

| Pair | Condition | First attempt passed | Final checks | Review | Attempts | Elapsed seconds | Failure cause |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| 101 | A | Pending | Pending | Pending | — | — | — |
| 101 | B | Pending | Pending | Pending | — | — | — |

Record input and output token counts where available, peak VRAM, candidate digest, model configuration, any interventions and links to the corresponding local evidence. Track the one-time cost of drafting the guidance separately.

**Decision rule.** If both conditions usually succeed on the first attempt, try a harder task before investing in more prompting. If B wins more pairs or needs fewer repairs at equal acceptance, repeat on fresh tasks and include guidance cost. If both fail, separate transport and edit failures from reasoning failures. If guidance hurts, inspect which constraint or example misdirected the worker. No outcome on this single file establishes general coding ability or savings.
