# Day summary 2026-11-26 (started late on 2026-11-25)

## 1. Custom "predict + observe" planner (s19)
- **Idea:** keep C2's days and the s18 rule arrival. In the evening, **watch** the sensor instead of predicting: after 17:00, one hour with nobody in the room sets it back until midnight. If someone comes back, the safeguard turns the heat on again.
- A learned warm-up margin was dropped: the plant already starts each warm-up early, per room, from its τ and the outdoor temperature.
- **Decided by the user:**
  - the timeout only;
  - tuned on 2024-25 by how often people come back (≤ 10 %, second setting ≤ 5 %);
  - the stability rule: the target must hold in both halves of the season;
  - an adaptive version that waits longer in rooms with many returns;
  - a seasonal re-tune for deployment;
  - a fair comparison row for the s18b departure rule.

## 2. s19a: tuning (2024-25 only)
- Data guard exact (0 differences with s18a).
- **VT10 = wait 1 h, from 17:00:** people come back on 7.3 % of days, and it sets back 3.55 h per used day (71 % of the perfect evening).
- **VT05 = wait 2 h, from 16:00:** 3.9 %, 2.88 h.
- The stability rule rejected "1 h from 16:00": it was 9.6 % on the season but 10.3 % in Jan–Mar.

## 3. s19b: one test (2025-26), both guards exact

| planner | saving | extra cold h |
|---|---|---|
| C2_safeguard (reference) | 2.70 % | 773 |
| rule arrival + rule departure (s18b) | 2.87 % | 450 |
| same, fair order | 2.88 % | 464 |
| **rule arrival + timeout VT10 (main)** | **2.92 %** | **481** |
| rule arrival + adaptive timeout | 2.84 % | 455 |
| C2 arrival + timeout VT10 | 3.08 % | 874 |

- **Best planner so far:** more saving than C2_safeguard (+0.22 pp) and 38 % fewer cold hours.
- **The timeout and the departure rule end up close** (+0.04 pp).
- **With C2's own arrival, the timeout gets almost the perfect-departure saving** (3.08 vs 3.12 %).
- **People came back more often in 2025-26** (12 % vs 7 % in every month). The adaptive version fixed the return rate but reacted to noise (5 days is too few), so it saved less.

## 4. Fixing the adaptive rule (post-hoc)
- **New rule:** wait longer only when a room's returns are above 10 % **with 95 % confidence** (Wilson lower bound). One return in 5 days no longer counts.
- **Checked on 2024-25 first (s19c):** the old rule overreacted there too (35 of 53 rooms raised). The new one raised only 9 of 53 confirmed rooms, but 15 of 21 unconfirmed rooms, where returns really are high.
- **Test (s19b v2, all earlier results unchanged):** 2.89 % / 462 h, with people coming back on 8.4 % of days (under target). Compare fixed k 2.92 % / 481 h / 11.9 %, and the old adaptive rule 2.84 % / 455 h / 5.8 %.
- The fixed rule stays the pre-declared main result. The fixed adaptive rule is the better choice for running it in future years.

## 5. Next
- Later: s11 (safeguard variants, 15 / 17 °C floor), e01 (kWh, payback), design document, Friday write-up.
- The adaptive fix is post-hoc: a clean test needs a new season of data (2026-27).
