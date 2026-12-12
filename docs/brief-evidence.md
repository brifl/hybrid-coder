# Local planning pilot on WSL

12 December 2026. This study records development failures as well as successful launches. The detailed-plan workflow remains available. No live project was changed. All pushes in the study used disposable file remotes.

**Checkpoint recommendation.** Keep detailed plans for real projects. Brief mode is experimental. The latest brief smoke blocked safely and no replay arm reached a release.

## Reproduction

Use the [operator setup](quickstart.md) with a local Qwen endpoint. From Hybrid Coder, point `LAB` at private storage outside the checkout. Place the pinned Project 001 checkout in `source` and a mirror containing all [Project 003 objects](../projects/003-setgo-replay/benchmark.json) in `controls.git`. Each new comparison uses a fresh run root.

```bash
HYBRID_CODER_TEST_SOURCE="$LAB/source" python3 -B -m unittest discover -s tests -v
~/.local/share/hybrid-coder/ruff-0.14.10/bin/ruff check --no-cache hybrid_coder tests bin
./bin/hybrid-coder smoke
./bin/hybrid-coder smoke --brief
./bin/hybrid-coder replay setgo-m3 --source-repo "$LAB/controls.git" --run-root "$LAB/pair-01"
```

The controller used the configured local `qwen4-35b-a3b`, a 65,536-token configured context, temperature 0.2 and a 16,384-token output cap. Brief calls requested JSON, thinking disabled and seed 101. Server adherence to seed and thinking settings is unknown. Detailed mode uses its existing adaptive options. Each request had a fresh context. Worker checks ran with Bubblewrap, private network and read-only input. No automatic frontier requests, per-file prompts or paid fallbacks.

## Automated evidence

At controller `1635a2f`, 122 tests passed in 120.239 seconds on WSL, Python 3.12.3 and Bubblewrap 0.9.0. Ruff 0.14.10 passed. The fixture suite covers v1 migration and replay, out-of-scope inputs, planning repair, interrupted generation, interrupted freeze, task repair, review correction, missing packs, modified artifacts, final check interruption, independent failure, targeted review, budget exhaustion, remote movement and lost push acknowledgement. Synthetic replay tests cover control failure, the two-arm freeze barrier, incomplete scoring and digest mismatch. One earlier full run correctly refused Project 001 resume when Codex committed during that test. The passing run held HEAD fixed.

## Live duration smoke

Seconds below are controller measurements through the last journal save. Generation measures dispatch to durable receipt including local transport. Check time measures sandbox runs. Active time includes the other stages. With no interruption, active and elapsed times agree within rounding. Counts are endpoint input and output tokens. The brief is 854 bytes and 144 words. Each launch uses a new Git identity and state directory.

| Launch | Calls | Input / output | Generation / checks / active seconds | Result |
| --- | ---: | ---: | ---: | --- |
| Brief 1 | 2 | 1,225 / 94 | 2.4 / 0 / 3.0 | The planner requested absent files twice. The controller now explicitly describes an empty export. |
| Brief 2 | 9 | 15,461 / 2,928 | 32.0 / 6.4 / 40.7 | Worker 18/18, independent 10/11. Qwen allowed a trailing newline. Final verification prevented publication. |
| Brief 3 | 4 | 4,193 / 3,073 | 25.9 / 0 / 26.6 | The validator rejected a valid negative test using an explicit assertion exception. Fixed the validator. |
| Brief 4 | 10 | 18,184 / 3,794 | 35.2 / 6.2 / 44.0 | Worker 17/17 and independent 11/11. One push of `2252b9f`. Clean replay. |
| Detailed | 2 | 2,039 / 1,404 | 11.3 / unknown / 13.5 elapsed | 11/11, one local push of c698d06 and clean replay. |
| Brief 5 | 8 | 16,689 / 3,282 | 28.0 / 1.5 / 30.5 | Overlapping tasks. Three attempts to recreate an existing file. |
| Brief 6 | 4 | 5,163 / 1,343 | 12.0 / 1.9 / 14.7 | Consolidated into one task after empty-project guidance changed. Worker 6/6, independent 10/11. Non-ASCII minutes failed. No push. |

The live setup probe passed on the disposable brief remote. The full suite preceded the last empty-project prompt change. Ruff passed after that change. Resume with the non-ASCII and duplicate task failures, then repeat the suite and both smokes. Keep all independent fixtures private.

Brief 4 used two planning calls, three test calls, three implementation calls, one repair and one review. Separate sandbox probes returned `125` for `duration.py 02:05` and `65` for `total_duration.py 0:00 001:05`. A trailing newline exited 2 with only `invalid duration` and a newline on stderr. The worker's own input validation test caught a trailing newline. Its parser went from 4/5 to 5/5 after repair. Inspection confirmed the notes describe the strict whole-string match, argument counts and error behavior. General whole-input guidance changed after the earlier failure, so the repeated duration example measures framework development and feasibility. It is a known task.

## Historical controls and blind comparison

Only the five pinned M2 Python modules and the brief entered each synthetic repository. A received the brief (1,709 bytes, 278 words). B also received the public interface card (2,915 bytes, 390 words). Each pair used matching model and controller settings with separate Git histories, profiles, sandboxes and state. No previous answer or held-out failure entered a worker prompt. Only development checks could trigger a repair. Targeted review and disabled publication applied to both arms.

Before generation the controller checked commit, tree and blob IDs. Original M2 passed **40/40**. Historical M3 passed **40/40 regression and 20/20 feature**. Unchanged M2 with the final pack passed **39/40 and 0/20**. These are harness controls. The historical solution has no comparable cost measurement.

| Arm | Calls | Input / output | Generation / checks / active seconds | Development outcome |
| --- | ---: | ---: | ---: | --- |
| 1A | 2 | 27,536 / 5,109 | 47.4 / 0 / 48.0 | Framework rejected redundant create context. Qwen's second plan had unordered shared writes. |
| 1B | 3 | 47,711 / 7,322 | 62.6 / 0 / 63.2 | Empty write set, then framework missed an explicit public HTTP route. |
| 2A | 2 | 30,259 / 5,967 | 46.2 / 0 / 46.9 | The validator missed qualified public functions. |
| 2B | 11 | 175,677 / 22,193 | 189.3 / 4.2 / 195.7 | Three unsuccessful storage edits. The proposed database lookup lacked a connection or database path. |
| 3A | 11 | 147,020 / 19,152 | 162.4 / 2.5 / 166.6 | A generated Python test printed extra output. The framework accepted that harness before freeze. Three unchanged edits exhausted formatting retries. |
| 3B | 13 | 196,562 / 25,772 | 220.5 / 4.8 / 227.9 | An anchor retry recovered the storage task. A generated test opened a SQL transaction before invoking an application operation. The nested transaction failed three times. |
| 4A | 12 | 150,948 / 20,501 | 172.0 / 3.3 / 177.1 | Schema passed. One anchor rejection, then 4/6 three times. Completing a chosen task left it selected. |
| 4B | 20 | 344,553 / 39,088 | 339.9 / 5.2 / 348.5 | Repaired storage and verified four tasks. Web routes passed 1/5. Three unchanged edits blocked further repairs. |

The last pair used controller 1635a2f. The four run roots were pair-01 through pair-04. Codex changed the framework between pairs after inspecting development failures. The third pair led to a pre-freeze output check and clearer transaction guidance. In 4B the check caught a noisy Python test and Qwen corrected it. A separate sandbox diagnostic on frozen 4B confirmed the failing fixture created zero projects before expecting a detail page for project 1. This was a fixture error. No candidate code or frozen tests were changed by a human or Codex.

**Zero accepted features in eight attempts.** Both arms were frozen before the score decision in every pair. All eight stopped without final release trees. Regression /40, feature /20 and overall /60 are unscored for every arm. A1 through A6 remain unverified at release level. Partial evidence in 4A shows a failure of A3. In 4B storage, project, split and page development cases passed, while the A6 fixture problem prevents a conclusion. No independent behavioral pass can be inferred. Codex inspected the last frozen receipts and setup for about 15 seconds. Human inspection time is unknown.

### Local costs by stage

Cells give calls, input/output tokens and generation seconds. Review and correction were never reached. Planning includes discovery and retries.

| Arm | Plan | Tests | Implementation | Repair |
| --- | --- | --- | --- | --- |
| 1A | 2 · 27536/5109 · 47.4 | — | — | — |
| 1B | 3 · 47711/7322 · 62.6 | — | — | — |
| 2A | 2 · 30259/5967 · 46.2 | — | — | — |
| 2B | 3 · 52122/8105 · 63.1 | 5 · 89482/11380 · 99.6 | 1 · 10956/1630 · 14.5 | 2 · 23117/1078 · 12.1 |
| 3A | 2 · 29919/4340 · 38.4 | 5 · 80899/13383 · 107.9 | 1 · 8760/1196 · 10.6 | 3 · 27442/233 · 5.5 |
| 3B | 3 · 51519/6551 · 55.7 | 5 · 85682/11741 · 98.4 | 2 · 22390/3165 · 28.0 | 3 · 36971/4315 · 38.4 |
| 4A | 2 · 29919/4340 · 37.6 | 5 · 79951/10917 · 87.8 | 2 · 15500/2919 · 24.7 | 3 · 25578/2325 · 21.9 |
| 4B | 3 · 51519/6551 · 55.3 | 6 · 104560/15428 · 125.9 | 5 · 74328/10872 · 94.2 | 6 · 114146/6237 · 64.5 |

The comparisons consumed 74 local calls, 1,120,266 input and 145,104 output tokens, 1,240.3 generation seconds and 1,274.1 active seconds. Historical controls separately took 28.4, 28.8, 30.9 and 28.4 verifier seconds. Offline audit of all 74 prompts found the card only in B and no complete held-out fixtures or changed reference files. No live SetGo checkout or upstream history was supplied.

Human preparation and review effort, Codex token cost and matched detailed-planning costs are unknown. One-time controller development and diagnostics are separate from recurring guidance. No savings percentage or repeatability claim is justified. Qwen can propose scoped edits, tests and repairs under independent gates. Keep frontier ownership of compatibility contracts, database transitions, independent examples and difficult review. Next improve fixture setup validation and handling of repeated unchanged edits. The changing controller makes these development trials unsuitable for estimating the card's causal effect.
