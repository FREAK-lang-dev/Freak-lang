category: std
---
`std::time` has dates, time zones, durations and stopwatches, shaped after C#'s
`DateTime`, `TimeSpan`, `TimeZoneInfo` and `Stopwatch`:
`datetime_from_ms(ms).in_zone("Europe/Bucharest").format("dddd, dd MMMM yyyy HH:mm")`.
Works on V3.5 and V4 on every platform, with the time zone database compiled in;
the [guide](docs/std-time.md) has a C# phrasebook.
