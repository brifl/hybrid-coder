# Start a repository

Clone Hybrid Coder once and configure your `.env` in that checkout. Use WSL with Python 3.11+, Git, Bubblewrap, and `prlimit` installed.

```bash
git clone https://github.com/brifl/hybrid-coder.git
cd hybrid-coder
cp .env.example .env
```

Set `HYBRID_CODER_BASE_URL` in `.env` to your Qwen or OpenAI-compatible model endpoint, including `/v1`. The defaults are:

```dotenv
HYBRID_CODER_ROOT=/mnt/c/src/
HYBRID_CODER_BASE_URL=http://127.0.0.1:33335/v1
HYBRID_CODER_API_KEY=
GITHUB_TOKEN=
HYBRID_CODER_BRANCH=main
HYBRID_CODER_MODEL=
```

Fill in the API key if your model server requires one. For Git access, use your existing SSH key or credential helper, or set `GITHUB_TOKEN` for an HTTPS GitHub URL. Leave `HYBRID_CODER_MODEL` empty for discovery, or set the exact served model ID when the server lists several models. `.env` is ignored by Git. Values are literal, quoted spaces and Windows line endings are supported, and existing environment variables take precedence.

Run one command with the target repo URL:

```bash
./hybrid-coder-start.sh https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
```

The script updates Hybrid Coder, installs the launchers in `~/.local/bin`, and clones the target into `/mnt/c/src/YOUR_PROJECT` or fast-forwards its existing checkout. It then launches the milestone in the remote branch's `.hybrid/plan.json`, authorizing a push when checks and the plan's review policy permit it. Repeat the same command to resume. After a milestone is published, commit the next plan with a new milestone ID to `main` and run the same command again.

The target repo must have its [plan, design docs and independent checks](plan-to-push.md) committed to `main`. The [sample plan](../examples/python-milestone/.hybrid/plan.json) shows the format. Local target edits or unpublished commits produce a recovery message. Local edits to Hybrid Coder are retained and the script uses that working copy.

The command prints the outcome and the path to `report.md`. For a separate status view, use the installed CLI from the target checkout:

```bash
cd /mnt/c/src/YOUR_PROJECT
~/.local/bin/hybrid-coder status --branch main
```
