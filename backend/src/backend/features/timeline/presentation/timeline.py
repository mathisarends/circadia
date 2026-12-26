from typing import Annotated

from fastapi import Query
from fastapi_canon import CanonResponse, Inject, Router

from backend.features.timeline.application import Records
from circadia.adapters.timeline import Page, Period, Snapshot

from . import security
from .errors import INVALID, UNAVAILABLE
from .schema import EventQuery, IntentSchema, PeriodQuery, ReceiptSchema

readers = Router(namespace="timeline", requires=security.read_home)
controllers = Router(namespace="timeline", requires=security.control_rooms)


@readers.get("/state", summary="Read the last known room states and their event cursor")
async def state(records: Inject[Records], room: str | None = None) -> Snapshot:
    return await records.state(room)


@readers.get("/events", summary="Catch up in delivery order after a sequence number")
async def events(
    query: Annotated[EventQuery, Query()], records: Inject[Records]
) -> Page:
    return await records.events(query.filters(), after=query.after, limit=query.limit)


@readers.get("/periods", summary="List overlapping periods, newest first")
async def periods(
    query: Annotated[PeriodQuery, Query()], records: Inject[Records]
) -> list[Period]:
    rows = await records.periods(
        query.filters(), offset=query.offset, limit=query.limit
    )
    return list(rows)


@controllers.post(
    "/rooms/{room}/intent",
    summary="Publish a non-retained request to the engine",
    response=CanonResponse.json(status=202),
    raises=[INVALID],
)
async def request(
    room: str, body: IntentSchema, records: Inject[Records]
) -> ReceiptSchema:
    identifier = body.identified()
    payload = body.model_dump_json(exclude_unset=True).encode()
    await records.request(room, payload)
    return ReceiptSchema(correlation_id=identifier)


router = Router(
    prefix="/timeline",
    tags=["timeline"],
    raises=[UNAVAILABLE],
    include=[readers, controllers],
)
