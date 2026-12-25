from smelt.rules import calls, forbid

forbid(
    "project/wall-clock-in-domain",
    calls.to("datetime.datetime.now").in_layer("domain"),
    hint=(
        "Pass the time in as an argument so that a replay decides like the live engine."
    ),
)

forbid(
    "project/monotonic-clock-in-domain",
    calls.to("time.monotonic").in_layer("domain"),
    hint=(
        "Pass the elapsed seconds in as an argument so that a replay decides like the "
        "live engine."
    ),
)

forbid(
    "project/wall-clock-in-application",
    calls.to("datetime.datetime.now").in_layer("application"),
    hint=(
        "Call local() on the injected Clock so that a replay decides like the live "
        "engine."
    ),
)

forbid(
    "project/monotonic-clock-in-application",
    calls.to("time.monotonic").in_layer("application"),
    hint=(
        "Call elapsed() on the injected Clock so that a replay decides like the live "
        "engine."
    ),
)
