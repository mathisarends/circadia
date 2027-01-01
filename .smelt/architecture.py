from smelt.architecture import calls, require

require(
    "wall-clock",
    calls.to("datetime.datetime.now").only_in_modules(
        "circadia.adapters.clock",
        "circadia.adapters.diagnostics",
        "circadia.adapters.zigbee",
        "circadia.calibration",
        "circadia.cli.**",
        "circadia.runtime",
    ),
    hint="Ask the injected Clock, so that a replay decides like the live engine.",
)
require(
    "monotonic-clock",
    calls.to("time.monotonic").only_in_modules("circadia.adapters.clock"),
    hint="Ask the injected Clock, so that a replay decides like the live engine.",
)
