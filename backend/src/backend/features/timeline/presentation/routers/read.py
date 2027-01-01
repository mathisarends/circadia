from typing import Annotated

from fastapi import Query
from fastapi_canon import Inject, Router

from backend.features.timeline.application import Records
from backend.features.timeline.domain import Permission
from backend.features.timeline.presentation.gates import allows
from backend.features.timeline.presentation.schemas import (
    EventQuery,
    Page,
    Period,
    PeriodQuery,
    Snapshot,
)

router = Router(namespace="timeline", requires=allows(Permission.READ))


@router.get("/state", summary="Read the last known room states and their event cursor")
async def state(records: Inject[Records], room: str | None = None) -> Snapshot:
    snapshot = await records.state(room)
    return Snapshot.model_validate(snapshot)


@router.get("/events", summary="Catch up in delivery order after a sequence number")
async def events(
    query: Annotated[EventQuery, Query()], records: Inject[Records]
) -> Page:
    page = await records.events(query.filters(), after=query.after, limit=query.limit)
    return Page.model_validate(page)


@router.get("/periods", summary="List overlapping periods, newest first")
async def periods(
    query: Annotated[PeriodQuery, Query()], records: Inject[Records]
) -> list[Period]:
    rows = await records.periods(
        query.filters(), offset=query.offset, limit=query.limit
    )
    return [Period.model_validate(row) for row in rows]
