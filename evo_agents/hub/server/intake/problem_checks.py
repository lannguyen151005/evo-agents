"""What a writer should check before evidence of an intake joins a problem that is no longer open. It changes no
status: the writer decides."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncConnection

from evo_agents.hub import problems
from evo_agents.hub.server.problems import service as project_problems

MAX_REASON_SHOWN = 100


async def warning_of(conn: AsyncConnection, held, signals: list[str]) -> str | None:
    code = problems.code(held.number)
    if held.status == problems.DROPPED:
        reason = (held.close_reason or "")[:MAX_REASON_SHOWN]
        return f"Check: {code} was dropped ({reason}). Lines do not reopen it: ask {held.owner} to decide again."
    if held.status != problems.SOLVED or not set(signals) & set(problems.PAIN_SIGNALS):
        return None
    closed = (await project_problems.solved_times(conn, [held])).get(held.id)
    since = f" on {closed.date()}" if closed else ""
    return (
        f"Check: {code} was solved{since} (owner {held.owner}). If these lines are from after that, "
        "the fix did not hold: reopen it."
    )
