# SetGo compatibility information for condition B

These are the public names and conventions for interoperability. Use the same feature brief as condition A. Choose your own task breakdown, helpers and tests.

## Data and calls

Keep `setgo_store.open_db`, the Task dict, existing project identity by normalized title and `ConflictError`. Version 2 adds `project_progress(project_id, result, next_task_id, revision)` keyed by project, and `task_sources(task_id, source_id, line_no)` keyed by task with unique source and line. Preserve foreign keys. An absent progress row means empty result, no choice and revision 1. Clearing an ineligible choice increments the progress revision once, including for updates made through the old task API.

In `setgo_projects.py`, expose these functions.

- `list_projects(conn)` returns dictionaries with exactly `id, title, result, next_task_id, revision`, ordered by title key and ID. Include projects with tasks or progress.
- `get_project(conn, project_id)` adds `tasks` containing every member, newest ID first.
- `save_progress(conn, project_id, revision, *, result, next_task_id)` returns the updated project with revision incremented once. Strip outer whitespace, preserve internal newlines and reject results longer than 2,000 characters. Use None to clear a choice.

In `setgo_split.py`, `split_lines(conn, source_id, revision, *, project, lines)` returns the destination project ID. Select 1–20 distinct one-based physical line numbers, counting blank lines. Require at least two nonblank lines in the source and no plan or deadline. Reuse its project if set. Preserve original capture and text, create matching capture/task pairs and retain the source's line numbers.

Invalid input or missing IDs raise `ValueError`. Stale revisions, an ineligible choice or source, and repeat splits raise `ConflictError`. Positive IDs and revisions must fit signed SQLite integers. Reject booleans.

## HTML and HTTP

In `setgo_project_pages.py`, expose `render_projects(projects)`, `render_project(project, day)` and `render_split(task)` returning HTML. Keep `setgo_web.make_app(db_path, today=None)`.

- Link lists to `/projects`. The empty index mentions Inbox. Project details use `/projects?id=ID`. When no choice is set say “Choose a next action”. Retain the existing `/act` form for Done and Today.
- “Make a plan” opens `/split?id=ID` for eligible tasks. Explain the move to Later. POST `/split` with `source_id`, `revision`, `project` and unchecked-by-default `line_N` checkboxes valued `1`.
- POST `/progress` takes `project_id`, `revision`, `result` and `next_task_id` (blank clears). Select only open members. Successful writes return empty 303 redirects to the project detail.
- Use 400 for invalid, unknown or repeated fields, 409 for conflicts, 405 for unsupported methods. Reject oversized numeric parameters including the existing `/next?after=` cursor.
