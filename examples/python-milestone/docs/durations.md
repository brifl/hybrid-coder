# Duration tools

Use only the Python standard library. `duration.py` exports `parse_duration(value: str) -> int`. Accept one or more ASCII decimal digits for minutes, a colon, and exactly two ASCII digits for seconds in the range 00 through 59. Leading zeros are allowed. Reject invalid values with `ValueError`.

`python3 duration.py M:SS` requires exactly one argument and prints the number of seconds as a decimal integer followed by LF. `python3 total_duration.py M:SS [M:SS ...]` requires at least one argument, imports the same converter and prints the sum in the same format. Both commands reject zero arguments. For invalid input or the wrong argument count leave stdout empty, write exactly `invalid duration` followed by LF to stderr and exit 2. Validate all durations before writing a result.
