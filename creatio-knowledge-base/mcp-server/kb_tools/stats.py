"""tool_stats and report_gap: what the server answered and what the agents did outside it."""

from __future__ import annotations

from pathlib import Path

import tool_stats as stats_log

import server


def tool_stats(days: int = 1) -> str:
    """Test and tool usage: summarize - show call sizes, errors, and gaps.
    What this server returned to the agents over the last `days` days (today included): calls, characters, the average and the
    largest answer per tool, the ten largest answers (tool and argument names, never values) and the share of answers that were cut
    with a `... N more` tail, and ends with the count of gaps recorded by `report_gap` (all of them, not per day). Read it to see
    which tool costs the most context and whether the gaps were recorded at all (zero gaps next to twenty `env_sql` calls is the
    signal), and with `errors: N` - the calls that raised (a parser that choked, a tool bug): each is one line of
    `.stats/errors.jsonl` with the tool, the argument names and the last frames, and the call itself answered
    `error: ...` instead of failing. The first line names the role profile the server runs with (`profile: <role> (<n> of <m> tools)`). The same table is
    `python mcp-server/tool_stats.py [days]`. Off when the server runs with CREATIO_KB_STATS=0. Reads
    `mcp-server/.stats/<date>.jsonl` and `dev/gaps/gaps.jsonl`, writes nothing."""
    profile = f"profile: all ({len(server.DEFINED)} tools)" if server.ROLE == "all" else f"profile: {server.ROLE} ({len(server.REGISTERED)} of {len(server.DEFINED)} tools)"
    rows = stats_log.read(days)
    summary = stats_log.summarise(rows, stats_log.read_gaps(), stats_log.read_errors(days))
    counts = ", ".join(f"{tool} {count}" for tool, count in sorted(server._FACT_COUNTS.items()))
    facts_line = f"\nfacts appended (session): {counts}" if counts else ""
    return f"{profile}\nrefused: {sum(row.get('refused') is True for row in rows)}{facts_line}\n{summary}"


def report_gap(kind: str, need: str, instead: str, script: str = "", task: str = "", text: str = "") -> str:
    """Recipe and tool gaps: report - record missing or unusable behavior and workarounds.
    You are about to write your own script, type a query no tool covers, look a value up by hand in the designer, or you just worked
    around a tool that answered wrong, cut or in a shape you could not use: record it here first, at that moment, not at the end.
    `kind`: `missing` (no tool does it), `misbehaved` (a tool did, wrongly or unusably: say what it answered and what you expected),
    `by-hand` (you did it outside the tools), `framework` (the test framework's DSL cannot express a step of a case - name the step in
    `need`, and what you did instead, a probe or nothing, in `instead`). `need`: what you needed, as a question. `instead`: what you did. `script`: the path of the
    script or SQL you wrote - the kit keeps a copy under `dev/gaps/scripts/`, so write it anywhere and never delete it. `task`: the task
    folder when there is one. `text`: a one-line query or command typed with no file - with `text` and no `script` the server writes it to
    `dev/gaps/scripts/<date>-<n>.txt` and records that path; a `missing` gap with neither is recorded with a warning. One line per gap; these lines and `tool_stats` are what the retrospective and the feedback round read,
    and a gap that is not recorded does not become a tool. No password in the text. Answer: the log file, the line number, the kept copy."""
    folder = stats_log.gaps_folder()
    typed = None
    try:
        if text.strip() and not script:
            if stats_log._SECRET_RE.search(text):
                raise ValueError("the log is read by other agents: no password, token or key in the text")
            scripts = folder / "scripts"
            scripts.mkdir(parents=True, exist_ok=True)
            today, n = stats_log.date.today().isoformat(), 1
            while (scripts / f"{today}-{n}.txt").exists():
                n += 1
            typed = script = str(scripts / f"{today}-{n}.txt")
            Path(script).write_text(text.strip() + "\n", encoding="utf-8")
        line = stats_log.record_gap(folder, kind, need, instead, script, task)
    except ValueError as exc:
        if typed:
            Path(typed).unlink(missing_ok=True)
        return f"refused: {exc}"
    n = len(stats_log.read_gaps(folder))
    answer = f"recorded: {folder / 'gaps.jsonl'} line {n}" + (f"; script kept as {line['script']}" if line["script"] else "")
    if kind == "missing" and not line["script"]:
        answer += "; no script, no text: the workaround is lost"
    return answer
