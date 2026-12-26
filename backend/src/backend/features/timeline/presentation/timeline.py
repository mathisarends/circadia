from typing import Annotated

from fastapi import Query, Response
from fastapi_canon import CanonResponse, Inject, Router

from backend.features.timeline.application import Access, Records
from backend.features.timeline.domain import Permission
from circadia.adapters.timeline import EventFilter, Page, Period, PeriodFilter, Snapshot

from .errors import DENIED, INVALID, UNAVAILABLE
from .schema import EventQuery, IntentSchema, PeriodQuery, ReceiptSchema
from .security import Credentials, authorize

router = Router(
    prefix="/timeline",
    namespace="timeline",
    tags=["timeline"],
    raises=[DENIED, UNAVAILABLE],
)


@router.get("/state", summary="Read the last known room states and their event cursor")
async def state(
    records: Inject[Records],
    access: Inject[Access],
    credentials: Credentials,
    response: Response,
    room: str | None = None,
) -> Snapshot:
    authorize(access, credentials, response)
    return await records.state(room)


@router.get("/events", summary="Catch up in delivery order after a sequence number")
async def events(
    query: Annotated[EventQuery, Query()],
    records: Inject[Records],
    access: Inject[Access],
    credentials: Credentials,
    response: Response,
) -> Page:
    authorize(access, credentials, response)
    filters = EventFilter(
        room=query.room,
        device=query.device,
        kind=query.kind,
        since=query.since,
        until=query.until,
    )
    return await records.events(filters, after=query.after, limit=query.limit)


@router.get("/periods", summary="List overlapping periods, newest first")
async def periods(
    query: Annotated[PeriodQuery, Query()],
    records: Inject[Records],
    access: Inject[Access],
    credentials: Credentials,
    response: Response,
) -> list[Period]:
    authorize(access, credentials, response)
    filters = PeriodFilter(
        room=query.room,
        device=query.device,
        metric=query.metric,
        since=query.since,
        until=query.until,
    )
    rows = await records.periods(filters, offset=query.offset, limit=query.limit)
    return list(rows)


@router.post(
    "/rooms/{room}/intent",
    summary="Publish a non-retained request to the engine",
    response=CanonResponse.json(status=202),
    raises=[INVALID],
)
async def request(
    room: str,
    body: IntentSchema,
    records: Inject[Records],
    access: Inject[Access],
    credentials: Credentials,
    response: Response,
) -> ReceiptSchema:
    authorize(access, credentials, response, scope=Permission.CONTROL)
    identifier = body.identified()
    payload = body.model_dump_json(exclude_unset=True).encode()
    await records.request(room, payload)
    return ReceiptSchema(correlation_id=identifier)
