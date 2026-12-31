from typing import Annotated

from fastapi import Query
from fastapi_canon import Inject, Router

from backend.features.timeline.application import Records
from backend.features.timeline.domain import Permission
from backend.features.timeline.presentation.gates import allows
from backend.features.timeline.presentation.schemas import PersonalQuery, StayQuery
from circadia.adapters.timeline import Household, Page, Stay

router = Router(namespace="timeline", requires=allows(Permission.PEOPLE))


@router.get(
    "/people", summary="Read private home and room evidence with a people token"
)
async def people(records: Inject[Records]) -> Household:
    return await records.people()


@router.get("/people/events", summary="Catch up on private phone and voice reports")
async def reports(
    query: Annotated[PersonalQuery, Query()], records: Inject[Records]
) -> Page:
    return await records.events(query.filters(), after=query.after, limit=query.limit)


@router.get(
    "/people/stays", summary="List individual home and room stays, newest first"
)
async def stays(
    query: Annotated[StayQuery, Query()], records: Inject[Records]
) -> list[Stay]:
    rows = await records.stays(query.filters(), offset=query.offset, limit=query.limit)
    return list(rows)
