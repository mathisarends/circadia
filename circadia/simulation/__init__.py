"""Stand-ins for the outside world, so Circadia can run without any hardware.

Each class implements a port from `circadia.application`, or z2mify's transport, in place
of a real adapter. The engine, the decision logic and the Zigbee2MQTT decoding are never
simulated.

A trace can make the lights unavailable or report a manual change. Both reach the engine
directly: Hue requests, responses and echo detection are not simulated.
"""

from .broker import TraceBroker
from .clock import VirtualClock
from .lights import DryRunLights, RecordingLights
from .publisher import NoPublisher
from .trace import TraceFrame, read_trace

__all__ = [
    "DryRunLights",
    "NoPublisher",
    "RecordingLights",
    "TraceBroker",
    "TraceFrame",
    "VirtualClock",
    "read_trace",
]
