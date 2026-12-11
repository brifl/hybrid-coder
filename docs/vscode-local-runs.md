# Unattended projects in VS Code

**Design status.** The Continue CLI example is available today. See the [README](../README.md#human--approve-and-start-one-milestone) for the controller's workflow and the sections below for the proposed VS Code extension.

## Try two unattended edits with Continue

Continue Agent mode has a tool permission prompt with **Continue** and **Cancel**. The tools icon in the input toolbar opens the policies for individual tools. An inline **Accept/Reject** diff is a separate edit interaction. The headless CLI, `cn -p`, can write and edit files without an editor approval dialog. The maintainers describe 2.0 as their final release. Use the CLI as a quick trial. [Agent policies](https://docs.continue.dev/ide-extensions/agent/how-to-customize) · [Inline edits](https://docs.continue.dev/ide-extensions/edit/quick-start) · [Headless mode](https://docs.continue.dev/cli/headless-mode) · [Project status](https://github.com/continuedev/continue#what-is-continue)

In the VS Code WSL terminal, use `cn --version` to check that the CLI is installed. The extension and CLI have separate installations. With Node.js 20 or later, the npm installation command is `npm install -g @continuedev/cli`. [CLI installation](https://github.com/continuedev/continue/tree/main/extensions/cli#installation)

Use a local Continue configuration file with Qwen as its sole chat model. If the working extension profile lists other providers, copy its `name`, `version`, `schema` and working Qwen `models` entry to a user-local file. Preserve its exact `model`, `apiBase`, tool capabilities and any credential reference it needs. Pass its path with `--config`. The example assumes `~/.continue/qwen-only.yaml`. The CLI accepts the IDE's YAML configuration format. [CLI configuration](https://docs.continue.dev/cli/configuration) · [OpenAI-compatible provider](https://docs.continue.dev/customize/model-providers/top-level/openai)

```bash
trial_dir="$(mktemp -d)"
(
  cd "$trial_dir" || exit 1
  cn --config "$HOME/.continue/qwen-only.yaml" \
    --allow Write --allow Edit --allow MultiEdit --exclude Bash \
    -p 'Create first.txt containing one, then second.txt containing two. Use file tools.'
)
printf 'Trial files are in %s\n' "$trial_dir"
```

Both files should exist with the requested contents after one command and zero file confirmations. This example explicitly excludes shell execution. CLI permission flags govern tool calls. A disposable directory alone provides no process isolation. If the model replies with prose or a tool error, inspect that response and the selected model's tool-call support. [Tool permissions](https://docs.continue.dev/cli/tool-permissions)

For an actual coding session, open a disposable development environment containing a target project, its dependencies, a short `TASK.md` and its test command. The following grants shell access inside that environment so the model can run tests and repair failures. Keep credentials out of the test environment and use a copy of the target. A prompt's repair budget gives the CLI guidance. Hybrid Coder will enforce its budget in the controller.

```bash
cn --config "$HOME/.continue/qwen-only.yaml" \
  --allow Write --allow Edit --allow MultiEdit --allow Bash \
  -p 'Implement TASK.md. Run its test command. Repair failures up to two times. Report changed files, actual test results, and any blocker.'
```

## Hybrid Coder user experience

A developer opens a target repo and chooses **Run Local Project**. They select an existing plan or enter a small goal under a saved project profile. For example, “Add a CSV export to the task list and cover the empty-list case.” The launch view shows the target revision, allowed files, checks, repair budget and **0 automatic frontier calls**. Pressing **Start** authorizes the run. A previously approved plan with the same scope can start from a single command.

The controller works through the authorized tasks. It applies edits in a separate candidate workspace, runs the named checks, gives Qwen the first actionable failure, and advances when a mechanically reviewed task passes. The developer can keep using their main checkout. Progress is visible in the status bar. A completed batch, a planned review or a blocker produces one notification with **Open Result**. A request to expand scope is saved with the job for that review. A targeted product decision can be resolved by the developer or explicitly sent to Codex.

On a simple goal, the existing project profile supplies the editable area, interfaces and acceptance checks. Qwen can propose task order within that scope. Where the goal requires an unknown interface or new acceptance criteria, a single planning conversation can supply them up front. A human or previously authorized check profile supplies the independent acceptance criteria.

## Extension and controller interfaces

Build a small TypeScript workspace extension. Use the same Python controller for VS Code, a terminal launch and an eventual Git trigger. Launch the controller on the workspace host so a WSL checkout uses the WSL filesystem, interpreter and local configuration. Activate run commands in trusted workspaces. A VS Code task that invokes the same controller is sufficient for the first implementation. [Remote extensions](https://code.visualstudio.com/api/advanced-topics/remote-extensions) · [VS Code tasks](https://code.visualstudio.com/docs/debugtest/tasks) · [Workspace trust](https://code.visualstudio.com/api/extension-guides/workspace-trust)

| Command | Extension responsibility | Controller responsibility |
| --- | --- | --- |
| **Run Local Project** | Collect the goal or plan and show the authorized scope once | Freeze inputs, reserve a run ID, acknowledge the start and launch a background worker |
| **Show Progress** | Display current task, attempts, last check and elapsed time | Return a persisted snapshot plus events after a sequence number |
| **Stop Run** | Send the run ID and show progress until stopped | Stop dispatch, cancel active inference/checks and record their outcomes |
| **Resume Run** | Select a stopped or interrupted run and display any decision needed | Reconcile unfinished operations and reuse evidence still valid for the same inputs |
| **Open Result** | Show the candidate diff in the native VS Code diff viewer, check results and preview link when available | Return the frozen base, candidate, evidence, remaining question and available actions |

Use a short-lived child process per command with a structured JSON request on stdin and one result on stdout. Launch the controller executable with an argument array. Treat prompts, paths, logs and model output as data. The controller starts a separate supervisor for active work, records its run ID and returns promptly. The extension retains the workspace, run ID and last displayed event sequence across reloads. Stopping the observer leaves the supervisor running. Host shutdown produces an interrupted run to reconcile when the workstation resumes.

The proposed start reply identifies the run and its first recorded event.

```json
{"version":1,"run_id":"run-42","state":"QUEUED","event_seq":1}
```

Each progress event identifies its task and attempt. This event records the start of a Python test run.

```json
{"version":1,"run_id":"run-42","seq":8,"state":"CHECKING","task_id":"csv-empty-list","attempt":2,"check_id":"python-unit"}
```

Generate a request ID before starting and retry with that ID after an uncertain reply. Persist state and event sequence together. Reopening the workspace queries the current snapshot and catches up from its last event. Deduplicate notifications by run and event sequence. The result view reads frozen candidate and base files. Applying the result to a working branch is a separate user action.

## Local model configuration

The reference installation runs **Qwen4-35B-A3B-GGUF with a 64K context window on a 24 GB RTX 4090**. Accept the operator's explicit OpenAI-compatible base URL, including an HTTPS reverse proxy ending in `/v1`. Store the address and exact served model ID in user-local settings. Resolve credentials on the controller's host. Keep private hostnames and tokens out of the public manifest and review packet.

Use the model ID from the working Continue configuration or the configured server's `GET /v1/models`. Send generation requests to its `/v1/chat/completions` endpoint, appending `chat/completions` only once. Keep the configured origin fixed across retries. If it is unavailable, save the run for resume. Budget source, instructions, tool results and response space inside the 64K context. Keep one active generation on the GPU to start. [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server)

## Acceptance for the extension

1. A single start completes a three-task fixture that edits an existing file, creates an authorized file, runs tests, repairs a seeded failure and continues to the next task. Count **zero per-file prompts** and **zero frontier requests**.
2. Close and reopen VS Code during inference. Reattach to the same run, show intervening events and produce one final notification. Repeating the original start request returns the existing run.
3. Try an out-of-scope edit. The controller preserves the candidate and reports the exact extra permission or revised plan needed. Earlier accepted work stays available.
4. Cancel during testing, then resume. The controller verifies termination and reruns any uncertain check. Disconnect the model server and verify that the run waits for the configured endpoint.

Full Codex should first prove case 1 through the headless controller. Implement the extension against that working interface. The worker uses the [skill design](worker-skills.md) to choose the instructions for each turn.
