# setgo-project-resume-replay

Baseline: none

## Goal

Help me pick up a project after a break. I want to see the last result and one chosen next action. When I have a multiline brain dump, I want to turn selected lines into tasks without losing the original.

## Constraints

Keep the existing Python standard library, SQLite and server-rendered HTML. Preserve ordinary capture, task editing, Today and Pick next. Upgrade existing version 1 databases to version 2 without losing data. Keep the current concurrency protections. Every multi-record change must be atomic. The app stays local.

## Acceptance

- A1 Existing databases upgrade safely and reopen with all data intact. A failed upgrade leaves the old database usable.
- A2 I can browse projects, save a last result and choose or clear one open member task. My choices survive a restart. Reject stale saves and tasks from a different project.
- A3 Completing, moving or making a chosen task ineligible clears the choice and keeps the result. Reopening the task does not restore the old choice.
- A4 I can select nonblank lines of an unplanned open task, assign a project and create one task per chosen line in source order. Preserve the original text and line links. Move the original to Later.
- A5 Invalid, stale or repeated submissions create no duplicates or partial writes. Preserve different lines with identical wording.
- A6 The list, project and split screens work through normal links and forms, escape user text and handle invalid inputs gracefully, including excessively long numeric parameters.

## Out of scope

No hosting, deployment, authentication, new dependencies, AI calls from the app or redesign of the existing task workflow.
