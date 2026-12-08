# Beta plan (DRAFT)

## Before the beta starts

The beta needs, from `release-checklist.md`: staging hosted, a production build on TestFlight
and Play internal testing, the coach and dietitian reviews done (testers follow real advice),
legal text in place, and Android walked once. The AI coach stays off unless the product owner
switches it on with a cap.

## Who

- **Wave 1, 2 weeks:** 10 to 15 people the team knows. Mix: beginners and people with 2+ years
  of training; at least 4 on Android; at least 4 vegetarian; at least 3 in a fat-loss goal; at
  least 2 training at home with little equipment.
- **Wave 2, 4 weeks:** 50 to 100 people from a waitlist, same mix. Four weeks so the
  maintenance estimate (it needs about 2 weeks of logs and weigh-ins) actually appears.
- Adults only. Nobody with an eating-disorder history is recruited for a fat-loss goal; the
  app's eating screen still runs for everyone.

## What we ask testers to do

- Week 1: the 15-step journey on their own phone, then 3 workouts.
- Every week: train as planned, log food at least 4 days, weigh in at least 3 days.
- Try one thing offline: start a workout in airplane mode.

## Feedback we want

1. **Safety (any time, top priority):** anything that felt unsafe, pushy or wrong about their
   body; pain during a prescribed exercise; a target that felt too low.
2. Did the plan fit their equipment and time? Were swaps sensible?
3. Did the calorie target and the weekly maintenance proposal feel believable?
4. Food search: what could they not find? (Indian foods especially.)
5. Where did they get stuck or lose a logged set?

Channels: an in-app link to a short form after each finished workout (to be built, or a
TestFlight / Play feedback link), plus a 20-minute call with 5 people per wave.

## What we watch (server side, no analytics SDK)

- Sync rejections and duplicate rates from `client_operations`.
- Error rate and p95 latency per route from the API logs.
- Coach refusals and proposal confirm / decline counts from the audit log.
- Account deletions and consent withdrawals.

## Go / no-go for public release

**No-go if any:**
- a safety report the reviewers judge real and unfixed;
- a lost or duplicated set or food entry that sync should have prevented;
- an open critical or high pen-test finding;
- Android journey not passed on a real phone;
- p95 over 300 ms on staging for set sync, food search or sync pull at beta load.

**Go when:** all of the above are clear, wave 2 retention at week 4 is reviewed by the
product owner, and the store privacy answers match the shipped build.
