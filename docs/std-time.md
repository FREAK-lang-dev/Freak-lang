# std::time

Dates, lengths of time, time zones and stopwatches, shaped after C#'s
`DateTime`, `TimeSpan`, `TimeZoneInfo` and `Stopwatch`. Pure FREAK, on V3.5 and
V4. The time zone database is compiled in, so it works the same on a machine
that has none.

```freak
use std::time::{datetime_from_ms, datetime_now, datetime_parse, stopwatch_start_new, timezone_find}

task main() -> void {
    -- Milliseconds to something readable.
    pilot t = datetime_from_ms(1798308636123).in_zone("Europe/Bucharest")
    say t.format("dddd, dd MMMM yyyy HH:mm")     -- Saturday, 26 December 2026 20:10
    say t.in_zone("Europe/Berlin").text()        -- 2026-12-26 19:10:36
    say t.iso()                                  -- 2026-12-26T20:10:36.123+02:00

    -- How long until New Year in Tokyo?
    pilot party = timezone_find("Asia/Tokyo").at(2027, 1, 1, 0, 0, 0)
    say party.since(t.clone()).human()           -- 4d 20h 49m 23s

    -- Text to a date. Nonsense is cursed, never a crash.
    pilot bad = datetime_parse("2026-02-30")
    if bad.cursed() { say bad.curse() }          -- no such date or time of day

    pilot watch = stopwatch_start_new()
    say datetime_now().text()
    say watch.elapsed().human()
}
```

## C# phrasebook

| C# | FREAK |
|---|---|
| `DateTime.Now`, `DateTime.UtcNow`, `DateTime.Today` | `datetime_now()`, `datetime_utc_now()`, `datetime_today()` |
| `new DateTime(2026, 12, 26, 20, 10, 0, DateTimeKind.Utc)` | `datetime_utc(2026, 12, 26, 20, 10, 0)`; `datetime_local(...)`, `datetime_in("Asia/Tokyo", ...)` |
| `DateTimeOffset.FromUnixTimeMilliseconds(ms)` | `datetime_from_ms(ms)`; back: `t.to_ms()` |
| `DateTimeOffset.FromUnixTimeSeconds(s)` | `datetime_from_seconds(s)`; back: `t.to_seconds()` |
| `DateTime.FromFileTimeUtc(n)` | `datetime_from_filetime(n)`; back: `t.to_filetime()` |
| `new DateTime(ticks)`, `t.Ticks` | `datetime_from_ticks(ticks)`, `t.utc_ticks()` |
| `t.Year` ... `t.Millisecond` | `t.year()` ... `t.millisecond()` |
| `t.DayOfWeek`, `t.DayOfYear` | `t.day_of_week()` (0 is Sunday), `t.day_name()`, `t.day_of_year()` |
| `ISOWeek.GetWeekOfYear(t)`, `ISOWeek.GetYear(t)` | `t.iso_week()`, `t.iso_week_year()` |
| `t.Date`, `t.TimeOfDay` | `t.date()`, `t.time_of_day()` |
| `t.AddDays(3)`, `t.AddMonths(1)`, `t.AddHours(2)` | `t.add_days(3)`, `t.add_months(1)`, `t.add_hours(2)` |
| `t + span`, `t - span`, `b - a` | `t.plus(span)`, `t.minus(span)`, `b.since(a)` |
| `a < b`, `a == b` | `a.is_before(b)`, `a.same_moment(b)`, `a.compare_to(b)` |
| `t.ToString("yyyy-MM-dd")` | `t.format("yyyy-MM-dd")`; also `t.text()` and `t.iso()` |
| `DateTime.TryParse(s, out t)` | `t = datetime_parse(s)`, then `t.cursed()` |
| `DateTime.ParseExact(s, "dd/MM/yyyy", ...)` | `datetime_parse_exact(s, "dd/MM/yyyy", "UTC")` |
| `DateTime.DaysInMonth(y, m)`, `IsLeapYear(y)` | `datetime_days_in_month(y, m)`, `datetime_is_leap_year(y)` |
| `TimeZoneInfo.FindSystemTimeZoneById(id)` | `timezone_find(id)`; `timezone_local()`, `timezone_utc()` |
| `TimeZoneInfo.ConvertTime(t, zone)` | `t.in_zone("Asia/Tokyo")` or `t.seen_from(zone)` |
| `t.ToUniversalTime()`, `t.ToLocalTime()` | `t.to_utc()`, `t.to_local()` |
| `zone.IsDaylightSavingTime(t)`, `IsAmbiguousTime`, `IsInvalidTime` | `t.is_daylight_saving()`, `t.is_ambiguous()`, `zone.skips(...)` |
| `TimeSpan.FromHours(2)`, `new TimeSpan(1, 2, 3, 4)` | `duration_hours(2)`, `duration_of(1, 2, 3, 4)` |
| `span.Hours`, `span.TotalHours` | `span.hours()`, `span.total_hours()` |
| `span.ToString()`, `span.ToString(@"hh\:mm")` | `span.text()`, `span.format("hh\\:mm")` |
| `TimeSpan.TryParse(s, out d)` | `r = duration_parse(s)`, then `r.worked` and `r.duration` |
| `Stopwatch.StartNew()`, `sw.ElapsedMilliseconds` | `stopwatch_start_new()`, `sw.elapsed_ms()`, `sw.elapsed()` |
| `Stopwatch.GetTimestamp()` | `instant_now()`, then `start.elapsed()` |
| `PeriodicTimer`, `Thread.Sleep(span)` | `periodic_timer(every).wait()`, `sleep_for(span)`, `sleep_until(t)` |

Extras C# has no short word for: `span.human()` (`1d 2h 3m 4s`), `t.ago()`
(`3 hours ago`, `in 2 days`) and `t.zone_short()` (`EET`).

`format` and `datetime_parse_exact` take C#'s letters with English names, as
`CultureInfo.InvariantCulture` does, and the one-letter forms (`"R"`, `"o"`,
`"u"`, `"d"` and so on).

On V4, a value you pass to a method moves. Pass `a.clone()` to keep `a`.

## What to know

- **A `DateTime` knows its zone.** It is a moment plus the zone it is read in,
  so there is no `Kind` to get wrong. Two that show different clocks can still
  be `same_moment`.
- **Cursed dates.** An impossible date, an unknown zone or unreadable text gives
  a cursed `DateTime`. `cursed()` tells and `curse()` says why. A date or zone
  made from it is cursed too, so one check after a chain of steps is enough, and
  printed it says so instead of showing a wrong date. Plain numbers and
  `Duration`s can't carry a curse: check before `year()`, `to_ms()` or `since()`.
- **Days are not 24 hours.** `add_days(1)` keeps the time of day when the clocks
  change overnight. `add_hours(24)` is exactly 24 hours.
- **Clocks going back** show an hour twice. You get the first one, and `twin()`
  gives the other. (C# picks the second.) Clocks going forward skip an hour, and
  a time in it lands an hour later, where C# throws.
- **Text without an offset is UTC** in `datetime_parse`. Use
  `datetime_parse_in(text, "Europe/Berlin")` when it is some place's clock.
- **Years 1 to 9999**, in ticks of 100 nanoseconds. Before 1970, a zone uses the
  offset it had on 1970-01-01.
- **`Duration` overflow** stops the program, as any `int` overflow does.
- **Measure with `Instant` or `Stopwatch`**, not with two dates: somebody can
  change the wall clock in between.

## Time zones

Zones are found by IANA name (`Europe/Bucharest`), Windows name (`W. Europe
Standard Time`) or offset (`+02:00`), in any case. The machine's own zone is, in
this order, `FREAK_TIME_ZONE`, `TZ`, the system setting, UTC; it is looked up
once per run.

`timezone_data_version()` names the IANA release inside. When a new one comes
out, `tools/time_zones.py` rewrites the table at the end of `std/time.fk`; its
header says how.

Using the module adds about a quarter of a megabyte to an LLVM build, most of it
that table. A program that doesn't say `use std::time` pays nothing.
