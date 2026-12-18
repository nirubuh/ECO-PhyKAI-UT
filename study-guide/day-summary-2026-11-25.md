# What we did on 2026-11-25, step by step

Continues [day-summary-2026-11-24.md](day-summary-2026-11-24.md). The full method and numbers are in `analysis/sim/README.md` (sections "s13 v2 and s13b results" to "s18a check"). All numbers below: main group = 72 unflagged rooms, central τ, with the presence safeguard unless stated.

## 1. Overnight runs and a stop
- The overnight chain finished s13 v2 (time-series, 23:06), s13b + a first comparison (23:07), Qwen2.5 (02:35) and Qwen3 (08:25).
- **At 09:39 everything stopped during Bonsai (278 of 1,817).** No Windows restart or sleep: the Claude desktop app restarted (most likely an update) and closed its Terminal panel tabs with the runs in them. Checked after the stop: all saved answers complete, valid and unique.
- **Fix:** `run_rest.py` (Bonsai resume → LLM summary → s10b → s16 → s15), started by the user in their **own PowerShell window**, outside the Claude app. Ran 10:12–16:53, no failures. Lesson: long runs go in the user's own window.
- A waiter script (`run_after_llm.py`) started s16 too early because the chain it waited for had already died; it was stopped within seconds, nothing was written.

## 2. Time-series models (s13 v2 + s13b)
- v2 = a full year of history + calibration on past weeks only. Probabilities became the best of any planner (Brier 0.070 vs C2's 0.085).
- **But no time-series planner beats C2 + safeguard:** best 2.37 % / 1,218 cold h vs 2.70 % / 773 h. They heat more unused days, save much less over Christmas, and warm up late more often.
- **TimesFM dropped** by the rule fixed in advance (worse than the small Chronos model, 17× slower).

## 3. LLM planners (s10 + s10b)
| | saving % | extra cold hours |
|---|---|---|
| C2 + safeguard (reference) | 2.70 | 773 |
| Qwen2.5-1.5B | 2.03 | 1,409 |
| Bonsai-1.7B | 1.75 | 1,566 |
| Qwen3-1.7B | 1.26 | 1,178 |
- All 5,451 answers valid; about 12–16 s per call, 6–8 h per model for a season.
- **All three LLMs are worse on both saving and comfort** (a fair, pre-registered test). Main reason: they barely use the closure calendar (Christmas saving 2–6 % vs 10 %).

## 4. s16: is the "hybrid" gain just a later start?
- C2 with its own arrival moved −1 / +1 / +2 h: 2.54 % / **335 h**, 2.70 / 773, 2.96 / 1,736, 3.19 / 2,723.
- The hybrids (C2 days + time-series arrival) lie on or just above this curve: their extra saving is mostly a later warm-up.
- **Starting one hour earlier cuts the extra cold hours by 57 % (773 → 335) for −0.16 pp.** Found on the test season, so it can only be used once chosen on other data.

## 5. Where the remaining saving is
- Perfect day plans would add only +0.21 pp (C2_rule 3.10 → oracle 3.31 %).
- **s17 (oracle departure):** setting rooms back after the last person leaves (true departure) adds **+0.42 pp** to C2 + safeguard (2.70 → 3.12 %), but +145 cold hours from colder mornings. Upper bound, about twice the day-plan room.

## 6. s18: arrival + departure models (design and first data step)
- **Design** (`analysis/sim/DESIGN-arrival-departure.md`): keep C2's days and the safeguard; predict an early arrival and a late departure with small quantile regressions on each room's own history (Pi-portable), refitted every Monday on earlier weeks.
- **Decided by the user:** tune on the 2024-25 season by day-level coverage, 90 % / 90 % (95 % / 95 % as a second setting); test once.
- **s18a, departure history** for Aug 2024 – Mar 2026: both checks exact (0 differences with s08's occupancy and s17's departures). A departure is known on 99.8 % of used days; median 19–20 h, **90th percentile 23 h** on every weekday.
- **Check of the late stays (train only):** 24 % of used days in the main rooms end at or after 22 h. These last stays are long (median 150 min), not short cleaning visits (2.3 %), and occur in 34 of 74 main rooms. Real late use or sensors that keep reporting presence cannot be told apart yet.

- **Light check (train heating months, 21–24 h):** in 39 main rooms the late stays are lit (people with the light on); in 18 rooms they are dark (85 % of that presence is a device-reported state, motion in only 12 % of slots); 3 mixed; 14 too few late stays to judge.
- **Decided by the user (D3):** fit the models only on confirmed rooms (39 lit + 14 too few = 53); the 21 unconfirmed rooms are simulated but reported apart. No data deleted.

## 7. s18 and s18b: the models and their one test
- **s18 fit (v2):** pooled quantile regressions, refitted every Monday; settings chosen on 2024-25 (confirmed rooms, 1,608 days). The simple rule now falls back to the last 28 days when it has too few same weekdays (user-approved fix), and both are scored on the same days.
  - Arrival: QR q 0.15 is on time on 90.1 % of days; the rule needs q 0.02 for 90.7 %. C2's own arrival is on time on only 81.7 %.
  - Departure: QR q 0.98 is not too early on 93.6 % of days; the rule reaches only 78.0 %.
- **s18b test (once, 2025-26, main 72 rooms, with safeguard; s09 check passed):**

| planner | saving | extra cold h |
|---|---|---|
| C2_safeguard (reference) | 2.70 % | 773 |
| C2 + QR arrival (90 %) | 2.54 % | 339 |
| C2 + QR arrival + QR departure (main candidate) | 2.59 % | 360 |
| C2 + rule arrival + rule departure | 2.87 % | 450 |
| C2 + rule departure only | 2.99 % | 824 |

- **The arrival model halves the cold hours** for −0.11 to −0.16 pp; this is the s16 "start 1 h earlier" result, now chosen without the test season.
- **The QR departure is too cautious** (+0.05 pp); the rule departure saves +0.29 pp, and the safeguard catches people who come back.
- **Rule arrival + rule departure is the only planner so far with more saving and fewer cold hours than C2_safeguard** (+0.17 pp, −42 % cold hours). It was a pre-declared row, but not the main candidate.
- Confirmed and unconfirmed rooms show the same pattern.

## 8. What this means
1. **No learned day planner beats the simple rule + safeguard** (logistic regression, time-series, LLM).
2. **Comfort depends mostly on when the warm-up starts.** A tuned early arrival halves the cold hours.
3. **Evenings give the extra saving.** A simple departure rule plus the safeguard gets about +0.3 pp of the +0.42 pp bound.
4. For the project's LLM aim: at 1.5–1.7 B on a CPU, an LLM is not a useful day planner. A role the rule cannot fill (explaining, reviewing) fits the payback rule better.

## 9. Next
- Possible: a milder setback when the model is unsure, or a learned per-room warm-up margin (new step, would need its own validation).
- Later: s11 (safeguard variants, 15 / 17 °C floor), e01 (kWh, payback), design document, Friday write-up.
