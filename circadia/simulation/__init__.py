"""Stand-ins for the outside world, so Circadia can run without any hardware.

Each class implements a port from `circadia.application` in place of a real adapter. The
engine, the decision logic and the Zigbee2MQTT decoding are never simulated.

Simulated lights accept every command and report nothing back. Failed writes, echo detection
and manual changes made in the Hue app can therefore not be observed here.
"""
