# Human quickstart

**Already set up?** Run this in WSL from your Hybrid Coder checkout. Replace the URL with your target repository.

```bash
./hybrid-coder-start.sh https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

This authorizes a push to `main` after all checks pass if the plan uses `mechanical` review. A `targeted` plan stops for review. Repeat the same command after an interruption. No per-file prompts.

**Did a task run out of submissions or formatting retries?** From the same Hybrid Coder checkout, use the original URL and add one flag.

```bash
./hybrid-coder-start.sh --retry-blocked https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

This keeps verified tasks, retries the blocked task on the same revision and continues the milestone with push enabled. A saved answer rejected by the previous release for Markdown fencing gets checked first. The controller only requests another edit if needed. Each explicit retry grants a fresh ten-minute round for that task. An ordinary launch leaves an exhausted run stopped.

## First time only

Use WSL2 with Python 3.11 or newer. On Ubuntu, install missing tools with `sudo apt install python3 git bubblewrap util-linux`. Skip the clone if you already have Hybrid Coder.

```bash
cd /mnt/c/src
git clone https://github.com/brifl/hybrid-coder.git
cd hybrid-coder
cp -n .env.example .env
nano .env
```

Set **`HYBRID_CODER_BASE_URL`** to your approved model API including `/v1`. Use HTTPS or HTTP on loopback. Set `HYBRID_CODER_API_KEY` only if the model needs a bearer key. Leave `HYBRID_CODER_MODEL` empty for discovery unless you need an exact served ID. Git uses your SSH key, credential helper or optional `GITHUB_TOKEN` for GitHub HTTPS. Keep `.env` private. Exported shell variables take precedence.

Have the frontier LLM follow **[docs/frontier-setup.md](frontier-setup.md)** to prepare the target. The plan, design docs and independent checks must be committed and pushed to the selected branch.

## Check setup without starting work

```bash
./hybrid-coder-start.sh --check https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

Look for the expected milestone, SHA and `Setup check passed`. This tests the remote plan, sandbox and one short model chat. It sends no project source and makes no push. Omit the URL to test just the workstation and model.

## After launch

The launcher updates Hybrid Coder, installs commands in `~/.local/bin` and clones or fast-forwards the target under `/mnt/c/src/`. Override the folder or branch with `HYBRID_CODER_ROOT` or `HYBRID_CODER_BRANCH`. The remote branch's `.hybrid/plan.json` selects the milestone. Use a new milestone ID for the next plan.

Read a saved run without contacting the model or remote from the **target** checkout.

```bash
cd /mnt/c/src/YOUR_PROJECT
~/.local/bin/hybrid-coder status --branch main
```

| Result | What to do |
| --- | --- |
| `PUBLISHED` | The remote confirmed the tested commit. Fast-forward your local target with `git pull --ff-only` on the selected branch. |
| `IN_REVIEW` | Inspect the saved diff and final checks. Publication is paused. |
| `ENVIRONMENT_BLOCKED` | Read the red error first. For HTTP 401 or 403 check model access and gateway permissions. Run `--check` again, then repeat the original launch. |
| `BLOCKED` | Read the red error and the attempt history. Use `--retry-blocked` only when the report offers it. |
| `PUSH_BLOCKED` or `REMOTE_MOVED` | Follow the recovery instructions in the report. Keep the saved run. |

Errors are red in a terminal. Redirected output, saved reports and terminals with `NO_COLOR=1` use plain text.
