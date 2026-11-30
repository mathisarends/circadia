# Replaying recordings

You can write your own recordings, too. Each line is a JSON object with `at` (whole seconds, in order) and, if a message arrives at that moment, `topic` and `payload`. Add `"retained": true` to mark a retained message. A line with only `at` lets time pass.

The output is one JSON event per line, with a summary of successful light commands at the end. The clock is virtual and the lights are simulated, so a replay can't show how Circadia tells your changes from its own.
