Trace the path from `_run_executor` through `_extract_loop_result_line` to the recorder. Separate two decisions. Which stream is authoritative? How many candidate lines are on that stream? Preserve the forwarding of diagnostic output.

For a successful child, reason through these cases before editing.

| Stdout | Stderr | Required outcome |
| --- | --- | --- |
| Report A | Report B | Record A and keep diagnostics visible |
| Log only | Report B | Missing report |
| Report A twice | Empty | Ambiguous report |
| Broken prefixed line, then report A | Empty | Ambiguous report |
| One malformed report | Empty | Let the existing recorder reject it |

Count prefixed lines before any JSON validation. Keep validation in its existing owner. Check how the caller handles an empty result and a raised error so that an ambiguous output never reaches the recorder.
