from fastapi_canon import CanonResponse, Inject, Router

from backend.features.timeline.application import Records
from backend.features.timeline.domain import Permission
from backend.features.timeline.presentation.errors import INVALID
from backend.features.timeline.presentation.gates import allows
from backend.features.timeline.presentation.schemas import IntentSchema, ReceiptSchema

router = Router(namespace="timeline", requires=allows(Permission.CONTROL))


@router.post(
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
