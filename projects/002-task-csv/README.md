# Task-list CSV exporter

This M2 batch starts from an empty Python project. The controller approves one file per guided task and advances on independent check results. The whole batch takes one launch and zero automatic frontier calls.

| Task | Qwen-owned file | Check |
| --- | --- | --- |
| Implement `export_tasks(tasks) -> str` | `exporter.py` | Four black-box cases against the Python API |
| Create the command-line entry point | `export_tasks.py` | The same four cases through the CLI |
| Write discoverable `unittest` tests | `test_exporter.py` | Four CLI cases plus required execution of the worker's tests |

Run `python3 export_tasks.py TASKS.json` from the reviewed candidate directory. Input is a UTF-8 JSON array. Each item has a nonempty string `title` and a boolean `completed`. The program writes CSV with a `title,completed` header, lowercase booleans, standard CSV quoting and LF line endings. An empty list emits the header and newline. Invalid input exits 2, writes a diagnostic to stderr and leaves stdout empty.

The [independent verifier](verify.py) freezes populated input, an empty list, a title with both a comma and quotes, and invalid input. It runs separately from the Qwen-owned tests. The M2 report includes the actual input and output from the CLI check once a candidate passes.

The [live evaluation report](../../docs/m2-live-evaluation.md#project-002--task-list-csv-exporter) includes the verified example, the local candidate command, and the API edge case found at review.

[Revision 2](revision-2/verify.py) adds an independent check for that API failure. The [live repair evidence](../../docs/plan-to-push-evidence.md#csv-revision-2) records the preserved baseline and Qwen's repair.
