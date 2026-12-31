from typing import Annotated

from fastapi import Query
from fastapi_canon import CanonResponse, Inject, Router

from backend.features.timeline.application import Records
from backend.features.timeline.domain import Permission
from backend.features.timeline.presentation.errors import (
    INVALID,
    REPORT_REJECTED,
    UNAVAILABLE,
)
from backend.features.timeline.presentation.gates import allows
from backend.features.timeline.presentation.schemas import (
    EventQuery,
    IntentSchema,
    PeriodQuery,
    PersonalQuery,
    ReceiptSchema,
    StayQuery,
)
from circadia.adapters.timeline import (
    Household,
    Page,
    Period,
    Snapshot,
    SpeakerReport,
    Stay,
)

readers = Router(namespace="timeline", requires=allows(Permission.READ))
controllers = Router(namespace="timeline", requires=allows(Permission.CONTROL))
personal = Router(namespace="timeline", requires=allows(Permission.PEOPLE))
observers = Router(namespace="timeline", requires=allows(Permission.OBSERVE))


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


@personal.get(
    "/people", summary="Read private home and room evidence with a people token"
)
async def people(records: Inject[Records]) -> Household:
    return await records.people()


@personal.get("/people/events", summary="Catch up on private phone and voice reports")
async def reports(
    query: Annotated[PersonalQuery, Query()], records: Inject[Records]
) -> Page:
    return await records.events(query.filters(), after=query.after, limit=query.limit)


@personal.get(
    "/people/stays", summary="List individual home and room stays, newest first"
)
async def stays(
    query: Annotated[StayQuery, Query()], records: Inject[Records]
) -> list[Stay]:
    rows = await records.stays(query.filters(), offset=query.offset, limit=query.limit)
    return list(rows)


@observers.post(
    "/observations/speaker",
    summary="Submit recent voice recognition metadata with an observation token",
    response=CanonResponse.json(status=202),
    raises=[REPORT_REJECTED],
)
async def recognize(body: SpeakerReport, records: Inject[Records]) -> ReceiptSchema:
    await records.speaker(body)
    return ReceiptSchema(correlation_id=str(body.id))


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
    include=[readers, controllers, personal, observers],
)
