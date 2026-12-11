# M2 live Qwen evaluation

On December 10, 2026, Qwen earned first-attempt acceptance in all ten Project 001 trials. It also completed all three Project 002 tasks on its first submission per task. The CSV application passed the frozen checks. Review rejected its Python API because one invalid input raised the wrong exception.

## Setup and evidence

- Controller revision `b6d7ea1` and Project 001 source revision `1a68f8fcaaf5a322a899e43cf3d85f4690a2a455`. Each trial checked the expected pinned baseline of 8/8 original checks and 5/10 contract checks before sending source to the model.
- The served model ID was `qwen4-35b-a3b` on the operator's RTX 4090 deployment. Server metadata reported one slot with a 65,536-token context. Requests used temperature 0.2 and an 8,192-token output cap. The controller sent paired seeds 101–105. This run did not measure seed reproducibility, peak VRAM, or the exact quantization and backend build.
- The configured HTTPS route returned HTTP 403 on discovery and chat. The operator identified the GPU host. An authenticated SSH port forward to its loopback API allowed discovery and a real chat probe from the WSL controller environment. Candidate code ran in a separate Bubblewrap sandbox with networking disabled and a read-only verifier.
- **Fixture evidence.** All 14 controller tests passed on WSL2 with the pinned source checkout, including isolation, offline repair, timeout and reply reuse. **Live evidence.** Qwen generated every evaluated candidate. **Review evidence.** Codex reviewed all eleven shuffled diffs before reading the comparison results. There were zero per-file approvals, zero automatic frontier calls, and zero human or Codex edits to the candidates.

## Project 001 · VIBE executor handoff

| Condition | First-attempt accepted | Eventually accepted | Median generation | Median prompt tokens | Median completion tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 5/5 | 5/5 | 13.35 s | 4,647 | 1,616 |
| Guided | 5/5 | 5/5 | 8.90 s | 4,831 | 929 |

Each trial used one submission, passed 18/18 checks, and passed blinded review. The patches selected only stdout reports, rejected multiple prefixed lines before parsing, and preserved the existing failure and diagnostic paths. There were zero live submission, check, or review failures in Project 001. No trial exercised repair, so live repair effectiveness remains unmeasured.

| Seed | Condition in run order | Generation (s) | Trial total (s) | Prompt tokens | Completion tokens |
| --- | --- | ---: | ---: | ---: | ---: |
| 101 | Ordinary | 13.34 | 21.39 | 4,647 | 1,282 |
| 101 | Guided | 8.90 | 16.72 | 4,831 | 929 |
| 102 | Guided | 11.59 | 19.30 | 4,831 | 1,499 |
| 102 | Ordinary | 13.35 | 21.17 | 4,647 | 1,616 |
| 103 | Ordinary | 7.89 | 15.57 | 4,647 | 1,016 |
| 103 | Guided | 9.24 | 16.96 | 4,831 | 1,174 |
| 104 | Guided | 5.89 | 13.60 | 4,831 | 753 |
| 104 | Ordinary | 14.33 | 22.04 | 4,647 | 1,844 |
| 105 | Ordinary | 22.66 | 30.32 | 4,647 | 2,954 |
| 105 | Guided | 6.47 | 14.24 | 4,831 | 725 |

Generation time uses the interval from dispatch to the durable reply and includes transport. Trial time includes setup and checks. Token counts come from the API. The guided prompt added 184 input tokens and had lower median completion token use and generation time on this task. The five pairs repeat one problem, so they give no cross-task estimate.

## Project 002 · Task-list CSV exporter

| Task | Independent checks | Generation (s) | Prompt tokens | Completion tokens |
| --- | ---: | ---: | ---: | ---: |
| Exporter | 4/4 | 38.08 | 302 | 4,760 |
| CLI | 4/4 | 13.96 | 1,038 | 1,609 |
| Worker-authored tests | 5/5 | 41.34 | 1,481 | 5,310 |

The batch took 94.49 seconds and three submissions. The CLI produced the expected populated, header-only, and quoted CSV. For malformed JSON and the tested invalid rows, it exited 2 with empty stdout and a diagnostic. The independent checks and the worker-authored tests ran in Bubblewrap.

All 11 Qwen-authored tests passed. They assert exact CSV text, row order, boolean spelling, input validation, and CLI exit codes and streams. In isolated review, the tests caught four separate in-memory faults involving the empty header, quote escaping, boolean spelling, and acceptance of invalid rows. The review probes left all candidate files untouched.

**Review finding.** Calling `export_tasks` with a row containing both an integer key and an unexpected string key raises `TypeError` when it sorts the extra keys. The API requires `ValueError` for invalid rows. The frozen checks and Qwen's 11 tests missed this case. CLI JSON object keys are strings, so the sample and frozen CLI cases remain usable. The candidate was rejected at review and preserved as generated.

### Try the generated CLI

The run directory is `$HOME/hybrid-coder-evaluations/m2-20261210-rfa367z8` in the WSL environment that ran the experiment. It contains `results.md`, the private attempt and review records, and the candidate at `csv/attempt-03/candidate`. The sample file was saved alongside the candidate history at `csv/example.json`.

```bash
run_root="$HOME/hybrid-coder-evaluations/m2-20261210-rfa367z8"
unshare -Urn python3 -B "$run_root/csv/attempt-03/candidate/export_tasks.py" "$run_root/csv/example.json"
```

Sample input and verified stdout.

```json
[{"title":"Edit, then say \"done\"","completed":false}]
```

```csv
title,completed
"Edit, then say ""done""",false
```

## Guidance for the next evaluation

- Keep the ordinary prompt as the baseline. Test the short guidance on fresh tasks that vary in difficulty and include cases where a first attempt can expose a useful repair signal. Measure guidance drafting time before treating the lower generation time here as a net saving.
- For API work, give Qwen the expected exception type and ask it to test invalid inputs that decoded CLI data cannot represent. Add an independent mixed-key case to a future CSV profile. Keep the frozen checks and outcomes from this run.
