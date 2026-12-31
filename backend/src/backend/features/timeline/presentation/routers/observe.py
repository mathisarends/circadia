from fastapi_canon import CanonResponse, Inject, Router

from backend.features.timeline.application import Records
from backend.features.timeline.domain import Permission
from backend.features.timeline.presentation.errors import REPORT_REJECTED
from backend.features.timeline.presentation.gates import allows
from backend.features.timeline.presentation.schemas import ReceiptSchema
from circadia.adapters.timeline import SpeakerReport

router = Router(namespace="timeline", requires=allows(Permission.OBSERVE))


@router.post(
    "/observations/speaker",
    summary="Submit recent voice recognition metadata with an observation token",
    response=CanonResponse.json(status=202),
    raises=[REPORT_REJECTED],
)
async def recognize(body: SpeakerReport, records: Inject[Records]) -> ReceiptSchema:
    await records.speaker(body)
    return ReceiptSchema(correlation_id=str(body.id))
