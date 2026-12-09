Fix executor report selection in the supplied VIBE runner. Change only `.codex/skills/vibe-run/scripts/vibe_run.py`. Work from the supplied source. Return a minimal edit with no unrelated cleanup.

The desired behavior is as follows.

- If the executor succeeds, accept exactly one result line from stdout. After trimming whitespace, a result line must start with `LOOP_RESULT:`. Ordinary logs and embedded references to the marker are harmless.
- Keep stderr diagnostics visible. Nothing on stderr may supply or replace the result.
- Reject zero or multiple result lines on stdout. Even identical duplicates and a malformed prefix line followed by a valid report count as multiple lines.
- Preserve nonzero exit handling, the existing missing-result diagnostic and the existing validation of a single report by `agentctl`. On failure, keep the existing controlled exit code 2 and leave the prior receipt untouched.
- Preserve existing runner behavior outside this change. Do not change tests, dependencies, command-line options or report format.

Use the response format at the end of the request. The controller runs the checks.
