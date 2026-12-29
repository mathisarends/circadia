from smelt.rules import calls, require

require(
    "project/wall-clock",
    calls.to("datetime.datetime.now").only_in_modules(
        "backend.features.*.infrastructure.**",
        "circadia.adapters.clock",
        "circadia.adapters.diagnostics",
        "circadia.adapters.zigbee",
        "circadia.calibration",
        "circadia.cli.**",
        "circadia.runtime",
    ),
    hint=(
        "Take the time as an argument or call local() on the injected Clock so that a "
        "replay decides like the live engine."
    ),
)

require(
    "project/monotonic-clock",
    calls.to("time.monotonic").only_in_modules(
        "backend.features.*.infrastructure.clock", "circadia.adapters.clock"
    ),
    hint=(
        "Take the elapsed seconds as an argument or call elapsed() on the injected "
        "Clock so that a replay decides like the live engine."
    ),
)
