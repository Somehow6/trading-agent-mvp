# Step 28 - Live Job Progress

## Goal

Users need to see where a long-running research or report job currently is, instead of waiting on a generic running status. The progress surface is intentionally tied to `job_runs`, not to a specific Agent implementation, so the UI can stay stable as the research chain evolves.

## Progress Model

Live progress is stored in `job_runs.result_json.progress`. This avoids a database migration and keeps queued, running, retrying, skipped, failed, and finished jobs in one polling API.

The payload contains:

- `current_step` and `current_step_label` for the visible active stage.
- `percent` for the compact progress bar.
- `message` for the current operation.
- `steps` for the task-detail timeline.
- `events` as a bounded recent history for debugging.

## Execution Flow

`execute_reliable_job()` now creates a `ProgressReporter` for every dashboard-triggered job. If the action handler accepts `progress`, it receives the reporter and can update granular phases. Older handlers that only accept `action` still run unchanged.

The daily report chain reports these user-facing phases:

- market snapshot
- base news collection
- web discovery
- first research graph pass
- major event deep expansion
- final research graph pass
- research persistence
- document evidence fetching
- report context assembly
- LLM report generation
- report save

Generic jobs such as proposals, paper execution, reconciliation, and standalone document fetches also write coarse progress updates.

## UI

The dashboard job table now shows a progress column and refreshes every two seconds through `/api/jobs`. The job-detail page loads the same JavaScript and refreshes `/api/jobs/{job_run_id}` every two seconds, so users can keep a detail page open while a report runs.

## Adding Future Stages

Pass the `progress` object down to the new job or Agent boundary and call:

```python
progress.update(
    "stage.id",
    "用户可读阶段名",
    42,
    message="当前正在做的事情。",
)
```

Use stable step IDs and keep labels user-facing. The UI should not need any conditional logic for new stages.
