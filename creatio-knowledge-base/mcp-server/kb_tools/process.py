"""The process family, with fire_timer: process runs started, listed and explained."""

from __future__ import annotations


import server


def run_process(env: str, process: str, params: str = "", results: str = "") -> str:
    """Process execution: run - start a business process and read its results.
    Start a business process on a clio environment (ProcessEngineService.svc/RunProcess) and read its run back in one
    answer: `confirmed`, `reconciled` or `unknown` with the process id or failure reason, each result parameter, then the run's `SysProcessLog` row -
    status, start, end and the first line of the error (`process_error` gives the whole error and the element it stopped
    on). `params` is a JSON object (`{"OrderId": "<guid>", "Quantity": 3}`), `results` a comma list of result parameter
    names. Ends with `exit code 1` when the engine refused it or the run is not completed (failed, or still waiting).
    A process whose only start is a timer is refused (`only contains automatic start events`) with the line `the process starts
    by timer: process_timers / fire_timer move its next fire to now + N s`. The second line is the start's `mutation` line (succeeded, failed -
effect unknown, not_started, or unknown: a lost answer is decided by the run's `SysProcessLog` row, never by a second start). Runs the process: whatever it writes is written. `env`: a clio name or a project.json path."""
    import json
    from creatio_schemas.runs import render_log
    try:
        values = json.loads(params) if params.strip() else {}
        if not isinstance(values, dict):
            raise ValueError("params must be a JSON object")
    except ValueError as e:
        return f"error: params: {e.args[0] if e.args else e}"
    names = [r.strip() for r in results.split(",") if r.strip()]

    def work(e):
        from creatio_schemas.transport import open_transport
        run = open_transport(None, "direct", environment=e).run_process(process.strip(), values, names)
        state, mutation = run["state"], run["mutation"]
        if state == "reconciled":
            outcome = mutation.postcondition
        elif run["success"]:
            outcome = f"processId {run['processId'] or '-'}"
        else:
            outcome = f"FAILED {run['error']}"
        lines = [f"run_process {process}: {state} {outcome}", mutation.line]
        lines += [f"  {n} = {json.dumps(run['results'].get(n), ensure_ascii=False)}" for n in names]
        log = None
        if run["processId"]:
            try:
                log = e.process_log(run["processId"])
                lines.append(render_log(log, run["processId"]))
            except (ValueError, RuntimeError) as err:
                lines.append(f"log: not read - {err.args[0] if err.args else err}")
        return "\n".join(lines + [f"exit code {0 if run['success'] and (log is None or log['state'] == 'completed') else 1}"])

    return server._answer(env, work)


def process_runs(env: str, process: str = "", record: str = "", since: str = "", until: str = "", limit: int = 20,
                 window: int = 30, time_zone: str = "", noise: str = "", steps: bool = False, element: str = "", status: str = "",
                 detail: bool = False) -> str:
    """Process runs: list - inspect execution status by process or record.
    What ran when this record changed (`record=UsrOrder:<id>`), or the runs of one process: the business-process runs of `SysProcessLog`, each with its start (UTC and `time_zone`), process, status,
    log id, owner and the first line of its error; the state in brackets is completed, running, failed or cancelled. `process` (name or UId - every copy of that schema) gives its newest
    `limit` runs; `record` (`<Entity>:<Id>`) gives every run that started within `window` seconds of a change of that
    record or of a row pointing at it (its details), oldest first - "what ran when the manager pressed the button".
    `since` / `until` (`YYYY-MM-DDTHH:MM`, UTC unless a zone is written) bound the start. `noise` (comma list of names or
    prefixes, as `project.json` `environment.noiseProcesses`) hides those processes with a line saying how many. `steps` prints
    under each run the elements it went through (`SysProcessElementLog`: caption, status, start .. end in UTC). A process with no run
    on a site whose `SysProcessLog` is empty answers `process logging is off`. `element` (its caption, or its element UId) with
    `status=running` instead counts the tasks of that element still open (`SysProcessElementLog`, no end date): the count, then one
    line per task - start, run id, the record the run waits on, the owner. A stuck one is cancelled by its run id with
    `env/proc-runs.py cancel` (dev sites only). The answer names the process and the user, the run id once; `detail=true` lifts the
    6000-character cap. Read-only. `env`: a clio name or a project.json path."""
    from creatio_schemas.runs import process_runs as _runs, render_runs
    return server._answer(env, lambda e: render_runs(_runs(e, process.strip() or None, record.strip() or None, since.strip() or None,
                                                    until.strip() or None, max(1, min(limit, 200)), max(0, window),
                                                    [n.strip() for n in noise.split(",") if n.strip()], time_zone or None, steps,
                                                    element.strip() or None, status.strip() or None)), details="process_runs", detail=detail, limit=0)


def process_timers(env: str, process: str, record: str = "", window: int = 30, time_zone: str = "", workspace: str = "") -> str:
    """Process timers: list - inspect pending fire times.
    The pending timers of a process (every copy of its schema), soonest first: the fire time in UTC and `time_zone`, the
    timer element's caption, its state, and the run and element ids. A timer is a Quartz trigger (`qrtz_triggers`) whose group is
    the id of the run's element in `SysProcessElementLog`; its time is .NET ticks, converted here. A timer-started process with no
    run is listed too: its CRON start trigger (group = the schema UId) as `(start timer)` with its CRON and trigger name, no run.
    `record` (`<Entity>:<Id>`) keeps the run timers of the runs that started within `window` seconds of a change of that record or
    of a row pointing at it. `workspace` (a packages folder or a package) names a start trigger's element instead of `(start timer)`. Read-only."""
    from creatio_schemas.runs import process_timers as _timers, render_timers
    return server._answer(env, lambda e: render_timers(_timers(e, process.strip(), record.strip() or None, max(0, window), time_zone or None, workspace.strip() or None)))


def fire_timer(env: str, process: str, record: str, project: str, timer: str = "", delay: int = 20, time_zone: str = "") -> str:
    """Timer execution: reschedule - bring a pending process timer forward.
    Moves one pending timer of the run around `record` (`<Entity>:<Id>`) to now + `delay` seconds, so the step after it can be
    checked without waiting a day, or, with `record` empty, the CRON start trigger of a timer-started process, so its first run starts
    now: `update qrtz_triggers set next_fire_time = <ticks> where trigger_name = ... and job_group = <element id>` (`trigger_group =
    <schema UId>` for a start trigger), then the row read back (`read back: due ... (<state>)`).
    WRITES to the site, and is refused unless `project` (a project.json path) marks the environment `"kind": "dev"` with a `clioName`
    equal to `env`: `refused: <env> is not a dev environment`. `timer` (a part of the element's caption, `start`, or its id) picks one when
    several timers wait. The only tool of this server that changes a site's scheduler."""
    from creatio_schemas.runs import fire_timer as _fire, render_fire

    def work(e):
        try:
            return render_fire(_fire(e, process.strip(), record.strip(), project.strip() or None, env, timer.strip(), max(0, delay), time_zone or None))
        except PermissionError as refusal:  # an OSError: _answer would print it as "error: ..."
            return str(refusal.args[0])

    return server._answer(env, work)


def process_error(env: str, log_id: str, time_zone: str = "", detail: bool = False) -> str:
    """Process error: read - retrieve a failed run's message chain.
    One run's error in full (`SysProcessLog.ErrorDescription` without the platform's stack frames, the message chain
    kept) and the element it stopped on (`SysProcessElementLog`: caption, status, start). `log_id` is the id
    `process_runs` or `run_process` printed. `detail=true` lifts the 6000-character cap. Read-only."""
    from creatio_schemas.runs import process_error as _error, render_error
    return server._answer(env, lambda e: render_error(_error(e, log_id.strip(), time_zone or None)), details="process_error", detail=detail, limit=0)
