# Implementation plan

[Overview](../README.md) · [Work contract](work-contract.md) · [Project 001](../projects/001-vibe-handoff/README.md)

**Builder for every milestone** — Codex. The local model is the subject of the experiment. Keep it outside the code and policy that govern the experiment.

## M0 · Freeze an evaluation target

**Available now.** Project 001 pins a public source revision, defines a proposed behavior, supplies a matched pair of prompts and runs eighteen checks using only Python's standard library. The original and a temporary reference change establish the offline baseline and positive control.

## M1 · Make one offline task reproducible

Implement this first. Use Python 3.11+ for the controller on Linux or WSL2. Keep modules small and make the user-facing command discoverable in the README. Start with Project 001 and a scripted worker.

1. Read the [manifest](../projects/001-vibe-handoff/task.json). Validate the version, task limits, permitted paths, pinned source and known check profile before any edit. Import a local fixture from the pinned target revision. Keep the controller checkout separate.
2. Compile the shared prompt and the selected guidance condition with identical source context. Record input hashes. Use fixed local responses to exercise a valid edit, a malformed reply, a prohibited path and a blocker. Keep control examples outside model-visible material.
3. Apply edits to a disposable candidate. Verify that the complete diff stays in scope. Execute the fixed verifier with an explicit time bound and capture both test groups. Map the original eight checks to `vibe-001-original` and the new ten to `vibe-001-contract`. A verifier error, timeout or missing check must remain distinguishable from a candidate failure.
4. Produce a concise local report and a resumable record. Bind them to the exact task, condition, input, candidate and verifier. A repeat of the same run must not duplicate completed work.

**Exit test.** From a clean setup, reproduce the pinned baseline, show that a known repair can reach review, reject an unauthorized edit, and recover safely after interrupting a check. Preserve the source export. Run without inference, account access, pushes, notifications or deployment. Document one working demo command and the observed results.

### First implementation prompt

> Implement M1 in this repository using Codex. Read AGENTS.md, the work contract and the Project 001 brief first. Deliver the smallest offline path from manifest to verified candidate and reproducible report. Use scripted responses, keep the original target untouched, test failure and recovery paths, and update the README with the exact command you ran. Stop at the M1 exit test. Report any part that remains unverified.

## M2 · Measure one real local worker

Use the existing Qwen4-35B-A3B-GGUF deployment with its 64K context. Take the base URL and exact served model ID from user-local configuration. Test a small edit and repair, record model and server settings, then run the matched comparison on fresh workspaces. Include malformed responses and timeouts. Cancel or preserve an interrupted trial at the configured endpoint.

**Exit test.** Produce the paired results table with reviewable diffs and failure causes. A low success rate is a valid result. Diagnose whether failures came from task ambiguity, context selection, response formatting, patch application, runtime or implementation before adding features.

The [first live pilot](m2-live-evaluation.md) records the completed comparison, the unattended CSV batch and the remaining CSV API review finding.

### First useful unattended project

After the controlled comparison, let a VS Code task launch a routine target project. Use the [local worker skills](worker-skills.md) to edit, create an approved file, run checks, repair a failure and advance through the batch. Follow the [unattended run acceptance cases](vscode-local-runs.md#acceptance-for-the-extension). The first case is the controller milestone. A successful run takes one kickoff, zero per-file prompts and zero automatic frontier calls.

## M3 · Validate the economics

The [brief mode](brief-mode.md) pilot is implemented. See [measured WSL evidence](brief-evidence.md). Follow the [implementation checkpoints](brief-mode-build.md) and [Project 003](../projects/003-setgo-replay/README.md). Measure the frontier work displaced by local planning, test authoring and review. Preserve the detailed-plan runner as the control and fallback. A SetGo replay alone does not finish the broader economics evaluation.

Try representative Python and TypeScript tasks, including one involving two modules and one requiring worker-written tests. Compare ordinary local, guided local and direct full Codex work against the same frozen criteria. Count planning and review overhead. Use a fresh task for final evaluation after changing prompts.

**Exit test.** Identify which task classes save frontier usage without unacceptable human rework or quality loss. Keep harder classes with the frontier model. If guidance costs as much as solving a class directly, simplify the workflow or stop delegating that class.

## M4 · Connect the review cycle

Build the small [VS Code workspace extension](vscode-local-runs.md#extension-and-controller-interfaces) on the proven controller interface. Add reattachment, native diff review, authorized Git publication and a single notification per decision. Support one manual review-and-revision cycle. [Plan-funded automatic review](frontier-access.md) is a later opt-in capability.

**Exit test.** A user starts one approved feature and gets one actionable review packet. A duplicate trigger, unrelated push, stale decision or usage cap cannot cause an extra frontier call or duplicate publication.

## M5 · Demonstrate a real preview

Deploy one small application to a private ARM64 preview on a Raspberry Pi 5. Verify the commit and one end-to-end user action. Demonstrate a failed candidate leaving the known-good preview available.

**Exit test.** The reviewer can open the intended build, identify its revision and see whether the real behavior works. The preview has no access to production data or coding credentials.

Use the controller from VS Code's terminal or a task until the run lifecycle works. The extension can then add workspace reattachment and checkpoint review. Additional agent roles and parallel workers should earn their cost on representative tasks.
