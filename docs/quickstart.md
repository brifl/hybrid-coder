# Hybrid Coder quickstart

## Install in WSL

Use Python 3.11+, Git, Bubblewrap (`bwrap`), and `prlimit` from `util-linux`. Open the Hybrid Coder checkout in WSL and run:

```bash
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/bin/hybrid-coder" "$HOME/.local/bin/hybrid-coder"
export PATH="$HOME/.local/bin:$PATH"
hybrid-coder implement --help
```

Set `HYBRID_CODER_BASE_URL` to the authorized Qwen API base URL ending in `/v1`. Set `HYBRID_CODER_API_KEY` if required, or use the [user-local settings file](../README.md#m2-live-evaluation). Keep the same endpoint settings when resuming. The launcher validates the pinned plan and probes the sandbox before asking Qwen to generate code.

## Create a disposable rehearsal

From the Hybrid Coder checkout, copy the [sample milestone](../examples/python-milestone/.hybrid/plan.json) into a new target repo, commit the plan and checks, and push them to a local test remote:

```bash
lab="$(mktemp -d)"
git init --bare --initial-branch=main "$lab/remote.git"
git init --initial-branch=main "$lab/target"
cp -a examples/python-milestone/. "$lab/target/"
git -C "$lab/target" remote add origin "$lab/remote.git"
git -C "$lab/target" add .
git -C "$lab/target" -c user.name='Plan Author' -c user.email=plan-author@localhost commit -m 'Plan duration tools'
git -C "$lab/target" push origin main
cd "$lab/target"
```

## Launch, check status, and resume

Run one launch from the target checkout. Qwen works through the converter and sum tasks without per-file approvals. A separate release case checks the combined program before the verified commit can be pushed.

```bash
hybrid-coder implement --branch main --push
```

From the same target checkout and state environment, check progress or read the final result. Status reads the local record offline.

```bash
hybrid-coder status --branch main --milestone duration-tools
```

The terminal prints `Verified task converter` once that receipt is saved. To rehearse recovery, interrupt at that receipt and rerun with the same milestone and endpoint settings. If the interrupt lands during a model call whose reply never reaches disk, the controller records the request as uncertain.

```bash
hybrid-coder implement --branch main --milestone duration-tools --push
```

Open `report.md` in the run directory printed by the command. It contains the pinned base, verified task counts, final checks, candidate commit and push outcome. If it says `REMOTE_MOVED`, inspect the preserved candidate, then commit an updated plan with a new milestone ID on the current remote tip and launch that ID. A targeted-review plan stops with a candidate for inspection. See the [plan format](plan-to-push.md) to prepare your own milestone and the [readiness evidence](release-readiness.md) for the observed rehearsal results.
