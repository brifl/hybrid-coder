# Human quickstart

**Already set up?** Run this in WSL from your Hybrid Coder checkout. Replace the URL with your target repository.

```bash
./hybrid-coder-start.sh https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

**Use that same command to start, resume or retry.** It authorizes a push to `main` after all checks pass if the plan uses `mechanical` review. A `targeted` plan stops for review. No per-file prompts.

For a **detailed plan**, if you see **Time budget expired before generation** or **Submission budget exhausted**, repeat the same command. It gives the blocked task a fresh ten-minute round on the same revision and keeps verified tasks. After an interruption, it reuses saved replies and resumes unfinished checks. Use `--no-retry-blocked` to leave an exhausted task stopped.

If Qwen runs out of output tokens, Hybrid Coder keeps the last complete candidate and requests JSON with thinking off on subsequent calls. No configuration change is needed.

An **invalid edit anchor** means Qwen's proposed text replacement could not identify one exact location. Hybrid Coder leaves the files intact and uses the existing formatting retry allowance. If the same case still fails after a new round, give the frontier reviewer the task, case ID and relevant design section. Keep the raw replies and database private.

## First time only

Use WSL2 with Python 3.11 or newer. On Ubuntu, install missing tools with `sudo apt install python3 git bubblewrap util-linux pipx`. Existing installations also need Ruff 0.14.10. The controller checks the version before it asks Qwen for code.

```bash
pipx install ruff==0.14.10
```

If you already use another Ruff or do not use pipx, install the pin privately in WSL instead. Install `python3-venv` if needed. Hybrid Coder looks here first, then on PATH and in `~/.local/bin`. You can leave the environment inactive.

```bash
pin="$HOME/.local/share/hybrid-coder/ruff-0.14.10"
python3 -m venv "$pin"
"$pin/bin/python" -m pip install --only-binary=:all: ruff==0.14.10
```

Skip the clone if you already have Hybrid Coder.

```bash
cd /mnt/c/src
git clone https://github.com/brifl/hybrid-coder.git
cd hybrid-coder
cp -n .env.example .env
nano .env
```

Set **`HYBRID_CODER_BASE_URL`** to your approved model API including `/v1`. Use HTTPS or HTTP on loopback. Set `HYBRID_CODER_API_KEY` only if the model needs a bearer key. Leave `HYBRID_CODER_MODEL` empty for discovery unless you need an exact served ID. Git uses your SSH key, credential helper or optional `GITHUB_TOKEN` for GitHub HTTPS. Keep `.env` private. Exported shell variables take precedence.

Have the frontier LLM follow **[docs/frontier-setup.md](frontier-setup.md)** to prepare the target. Push the detailed plan, design docs and independent checks to the selected branch, or follow the brief path below.

## Check setup without starting work

```bash
./hybrid-coder-start.sh --check https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

Look for the expected milestone, SHA, `Ruff OK`, `Sandbox OK` and `Setup check passed`. This tests the remote plan, formatting tool, sandbox and one short model chat. It sends no project source and makes no push. Omit the URL to test just the workstation and model.

## Use a brief

The pilot supports a single directory of Python modules. Start with a low-risk feature. Commit [a brief](../examples/brief-milestone/.hybrid/brief.md) at `.hybrid/brief.md` on the remote. If the previous plan remains, name its exact ID after `Baseline:`. Without a plan write `Baseline: none`.

Approve the source scope once, in WSL. This example allows reading and editing root-level Python modules. Use `--pattern 'src/app_*.py'` for a narrower project. Run the profile command from the target checkout with its normal origin. A first launch without a profile clones the project and stops before sending source.

```bash
cd /mnt/c/src/YOUR_PROJECT
/mnt/c/src/hybrid-coder/bin/hybrid-coder profile --branch main --pattern '*.py'
```

Review the printed local file. Check for secrets in the approved source and exclude sensitive modules in `protect`. Keep `review` set to `targeted` while evaluating. See [profile fields and coverage](brief-mode.md#workstation-profile). Never commit this file.

```bash
cd /mnt/c/src/hybrid-coder
./hybrid-coder-start.sh --check https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
./hybrid-coder-start.sh https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

The first command shows the pin, scope and missing independent coverage. The second launches or resumes. Offline `status` shows stage costs and the private pack location. A brief has a **persistent** ceiling of 32 calls and 30 active minutes by default. The current task has a separate three-submission and two-format-retry limit. Remaining milestone calls cannot reopen an exhausted task. Repeating a blocked brief cannot buy more calls. For a failed proposal or frozen-test defect, keep the evidence and resolve the first conflict before committing a new brief ID. For missing coverage, supply the smallest independent example for each missing criterion or retain manual review.

## Try a real coding run

From the Hybrid Coder checkout with your normal `.env`, run this once after an upgrade.

```bash
./bin/hybrid-coder smoke
./bin/hybrid-coder smoke --brief
```

The second command supplies just the brief and keeps the eleven independent cases private. It also requires passing Qwen-authored tests. Both commands use your configured model, Bubblewrap, Ruff and Git. Each invocation creates a fresh temporary project and a local bare remote. Only local file transport is enabled for Git. The example checks seven cases for a converter and three for a sum command. It repeats those ten plus an independent integration case on the release commit.

Look for **Smoke passed**. It confirms one local push, the frontier handoff, a clean fast-forwarded example and a replay with zero additional calls or pushes. In the printed temporary directory, open `example/.hybrid/state.md` and compare `example/docs/implemented/duration-tools.md` with the Python files. The diagnostic log appears only if an event occurred. Review the notes for accuracy. The temporary directory contains private evidence and may disappear on restart. Another smoke command starts fresh.

## After launch

The launcher updates Hybrid Coder on a clean `main` checkout. It keeps an explicitly selected review branch or detached revision. It installs commands in `~/.local/bin` and clones or fast-forwards the target under `/mnt/c/src/`. Override the target folder or branch with `HYBRID_CODER_ROOT` or `HYBRID_CODER_BRANCH`. The remote branch's brief or detailed plan selects the milestone. Use a new milestone ID for the next plan.

Keep **`.hybrid/state.md` in the target checkout** open in VS Code. Read the heading and the action below it. While Qwen or the controller owns the work, you can leave it running. When the owner is Human or Frontier, follow that action. The UTC time is the last saved step. If the process dies abruptly, a file cannot detect that by itself. Repeat the launch to reconcile the receipts.

Read a saved run from the **target** checkout without contacting the model or remote.

```bash
cd /mnt/c/src/YOUR_PROJECT
cat .hybrid/state.md
~/.local/bin/hybrid-coder status --branch main
```

| Result | What to do |
| --- | --- |
| `PUBLISHED` | The remote confirmed the tested commit. Fast-forward your local target with `git pull --ff-only` on the selected branch. |
| `IN_REVIEW` | Inspect the saved diff and final checks. Publication is paused. |
| `INTERRUPTED` | Repeat the same launch. A saved reply or completed check is reused. A request without a saved reply stops for reconciliation. |
| `ENVIRONMENT_BLOCKED` | Read the red error first. For HTTP 401 or 403 check model access and gateway permissions. Run `--check` again, then repeat the original launch. |
| `BLOCKED` | For detailed plans repeat the launch for an exhausted budget or expired round. Brief budgets persist. Check the stage and remedy in the report. If a model request is uncertain or an individual case timed out, inspect the saved run before starting new work. |
| `PUSH_BLOCKED` | Fix Git access and repeat the launch. The controller checks the remote for the tested commit before any further push. |
| `REMOTE_MOVED` | Keep the saved candidate. Ask the frontier reviewer to reconcile it with the new branch head and prepare a fresh milestone ID. |

Errors are red in a terminal. Redirected output, saved reports and terminals with `NO_COLOR=1` use plain text.

## Learn from retries

In the target checkout, open `.hybrid/diagnostics.jsonl` after the first issue. Each line is one event. A `resumed` event follows an interruption. A `recovery_started` event marks an authorized new round or deadline renewal. A repaired task adds `recovered` when its checks pass. To count events across milestones, run this in the target root.

```bash
python3 - <<'PY'
from collections import Counter
import json
from pathlib import Path
log = Path(".hybrid/diagnostics.jsonl")
events = Counter()
if log.exists():
    for line in log.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        events[(row.get("milestone"), row.get("task"), row["event"])] += 1
for key, count in events.most_common():
    print(count, *key)
PY
```

Look for repeated case IDs, rejected edits and `confusion` events. A short, reviewed example can help the frontier model clarify the next contract. A pattern across different projects may justify a shared prompt change. Treat the file as private. Free text can contain sensitive details even after redaction.

The controller excludes the two local files through Git's local exclude file, including in older projects. Keep the example [ignore rules](../examples/python-milestone/.gitignore) in new projects. Commit the plan and checks normally. A run never needs the log to resume. The durable record lives in the run directory printed by `status`.

After publication, give the frontier model the project URL, branch and milestone ID. It can read `docs/implemented/<milestone>.md` and the matching commit. No need to paste a private log.
