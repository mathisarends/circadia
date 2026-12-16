"""Current lamp and sensor values for the live view."""

from dataclasses import dataclass, replace
from datetime import datetime

from circadia.domain import SensorReportEvent
from circadia.status import LampReport


@dataclass(frozen=True)
class LampStatus:
    """Unknown values are None until the bridge reports them."""

    on: bool | None = None
    brightness: float | None = None
    kelvin: int | None = None
    color: str | None = None
    reachable: bool = True

    def reported(self, report: LampReport) -> "LampStatus":
        kelvin, color = self.kelvin, self.color
        if report.kelvin is not None:
            kelvin, color = report.kelvin, None
        elif report.color is not None:
            kelvin, color = None, report.color
        return replace(
            self,
            on=self.on if report.on is None else report.on,
            brightness=self.brightness if report.brightness is None else report.brightness,
            kelvin=kelvin,
            color=color,
        )


@dataclass(frozen=True)
class SensorStatus:
    """The last readings and when they arrived. A reading stays after its sensor goes offline."""

    online: bool | None = None
    active: bool | None = None
    lux: float | None = None
    battery: float | None = None
    reported_at: datetime | None = None

    def reported(self, report: SensorReportEvent, at: datetime) -> "SensorStatus":
        return replace(
            self,
            active=self.active if report.active is None else report.active,
            lux=self.lux if report.lux is None else report.lux,
            battery=self.battery if report.battery is None else report.battery,
            reported_at=at,
        )
