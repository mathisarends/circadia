"""Stand-ins for the outside world, so Circadia can run without any hardware.

Each class implements a port from `circadia.application` in place of a real adapter. The
engine, the decision logic and the Zigbee2MQTT decoding are never simulated.

Simulated lights accept every command and report nothing back. Failed writes, echo detection
and manual changes made in the Hue app can therefore not be observed here.
"""

from .clock import VirtualClock
from .lights import DryRunLights, RecordingLights
from .publisher import NoPublisher
from .trace import read_trace

__all__ = ["DryRunLights", "NoPublisher", "RecordingLights", "VirtualClock", "read_trace"]
