# duration-brief-01

Baseline: none

## Goal

Let a user convert one duration or total several from the terminal.

## Constraints

Use Python 3.11 and the standard library. Accept ASCII M:SS with one or more digits for minutes and exactly two for seconds, from 00 through 59. Allow leading zeros. Whitespace and signs are invalid.

## Acceptance

- A1 Running duration.py with exactly one valid argument prints its integer seconds and a newline. For 02:05 the result is 125.
- A2 Running total_duration.py with one or more valid arguments prints their sum in seconds and a newline. For 0:00 and 001:05 the result is 65.
- A3 Bad input or argument count exits 2 with only “invalid duration” and a newline on stderr. Never emit a partial total. Valid commands exit 0 with empty stderr.

## Out of scope

No interactive mode, packaging or dependencies.
