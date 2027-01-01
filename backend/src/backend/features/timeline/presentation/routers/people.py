from typing import Annotated

from fastapi import Query
from fastapi_canon import Inject, Router

from backend.features.timeline.application import Records
from backend.features.timeline.domain import Permission
from backend.features.timeline.presentation.gates import allows
from backend.features.timeline.presentation.schemas import (
    Household,
    Page,
    PersonalQuery,
    Stay,
    StayQuery,
)

router = Router(namespace="timeline", requires=allows(Permission.PEOPLE))


@router.get(
    "/people", summary="Read private home and room evidence with a people token"
)
async def people(records: Inject[Records]) -> Household:
    household = await records.people()
    return Household.model_validate(household)


@router.get("/people/events", summary="Catch up on private phone and voice reports")
async def reports(
    query: Annotated[PersonalQuery, Query()], records: Inject[Records]
) -> Page:
    page = await records.events(query.filters(), after=query.after, limit=query.limit)
    return Page.model_validate(page)


@router.get(
    "/people/stays", summary="List individual home and room stays, newest first"
)
async def stays(
    query: Annotated[StayQuery, Query()], records: Inject[Records]
) -> list[Stay]:
    rows = await records.stays(query.filters(), offset=query.offset, limit=query.limit)
    return [Stay.model_validate(row) for row in rows]
