from typing import Annotated

from fastapi import Query
from fastapi_canon import Inject, Router

from backend.features.timeline.application import Records
from backend.features.timeline.domain import Permission
from backend.features.timeline.presentation.gates import allows
from backend.features.timeline.presentation.schemas import EventQuery, PeriodQuery
from circadia.adapters.timeline import Page, Period, Snapshot

router = Router(namespace="timeline", requires=allows(Permission.READ))


@router.get("/state", summary="Read the last known room states and their event cursor")
async def state(records: Inject[Records], room: str | None = None) -> Snapshot:
    return await records.state(room)


@router.get("/events", summary="Catch up in delivery order after a sequence number")
async def events(
    query: Annotated[EventQuery, Query()], records: Inject[Records]
) -> Page:
    return await records.events(query.filters(), after=query.after, limit=query.limit)


@router.get("/periods", summary="List overlapping periods, newest first")
async def periods(
    query: Annotated[PeriodQuery, Query()], records: Inject[Records]
) -> list[Period]:
    rows = await records.periods(
        query.filters(), offset=query.offset, limit=query.limit
    )
    return list(rows)
