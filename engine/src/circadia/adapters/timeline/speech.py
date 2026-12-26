from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from circadia.adapters.timeline.events import Observation, Recognition
from circadia.config import Config

_MAX_AGE = timedelta(seconds=60)
_FUTURE = timedelta(seconds=5)


class SpeakerReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    id: UUID
    occurred_at: AwareDatetime
    room: str = Field(min_length=1, max_length=128)
    person: str = Field(pattern=r"^[a-z][a-z0-9_-]*$", max_length=128)
    confidence: float = Field(ge=0, le=1, strict=True)

    def observation(self, config: Config, now: datetime) -> Observation:
        presence = config.home.presence
        if not presence.accept_speakers or self.person not in presence.people:
            raise ValueError("Unregistered speaker")
        if self.room not in config.home.rooms:
            raise ValueError("Unknown observation room")
        age = now.astimezone(UTC) - self.occurred_at.astimezone(UTC)
        if not -_FUTURE <= age <= _MAX_AGE:
            raise ValueError("Speaker report outside the observation window")
        return Observation(
            id=uuid5(NAMESPACE_URL, f"circadia:speaker:{self.id}"),
            occurred_at=self.occurred_at,
            correlation_id=str(self.id),
            source="speaker",
            room=self.room,
            payload=Recognition(person=self.person, confidence=self.confidence),
        )
