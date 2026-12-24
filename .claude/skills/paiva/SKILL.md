---
name: paiva
description: Autonomous work day in mgterminal. In the morning the day's runs are brainstormed and planned together with the user; once the user approves the plan, Claude continues development through the day, delegating to the financial-reviewer and evaluator agents. Started with `/paiva <ideas>`. Also use when the user asks about the day's status or the evening report.
---

# Work day

The state is in the file `docs/daily/<YYYY-MM-DD>.md`, not in the conversation.
Always read it first — the context may have been compacted or the session
restarted.

Follow the **Autonomous work** section of CLAUDE.md — its rules are binding.

## 1. Morning: brainstorming and planning together (the file does not exist yet)

The user is present. **Do not run any program before approval** (tests may
always be run).

1. **Brainstorm with the user.** Start from the user's ideas; bring your own
   suggestions and raise risks and dependencies. Ask when different
   interpretations would lead to different work.
2. **Plan the day's runs.** Split the work into tasks whose completion can be
   verified (a test passes, a number changes, a report is written). Mark who does
   it (`[me]`, `[financial-reviewer]`, `[evaluator]`). List separately **every run**
   needed during the day: data fetches (SEC, Yahoo), package installs, `ingest`,
   starting Ollama, restarting the app, agent runs — what, why and estimated
   duration.
3. **Ask for approval.** Show the plan and the run list and ask for permission.
   The user can remove or change runs.
4. After approval:
   - `git checkout main && git pull origin main`
   - `git checkout -b dev/<YYYY-MM-DD>` (if the branch already exists, switch to it)
   - write the day file from the template; the user's ideas **verbatim** in the
     `Instructions` section and the approved runs in the `Approved runs` section
   - commit: `paiva <date>: plan`
   - start the loop: `/loop /paiva`

## 2. Work cycle (the file exists)

1. Read the day file. Pick the first unfinished task that nothing blocks.
   **Run only the runs listed in the `Approved runs` section** (and tests). If a
   task needs a run that is not on the list, treat it as being stuck (below) —
   do not run it.
2. Do it, or delegate:
   - **financial-reviewer** — is a relationship meaningful and correctly typed,
     rules for edge cases. Give a scoped question and the sample size.
   - **evaluator** — reference set and measurement. Always before an extraction
     change is claimed to be an improvement.
   - Delegate to the background if you can do something else meanwhile. Do not
     delegate small work — a cold start costs more than the task.
3. When a task is done:
   - `python -m pytest -q` passes before the commit
   - mark the task done and add one line to the `Log` section: what, result, number
   - commit to the branch, `git push origin dev/<date>`
4. Move on to the next. Do not stop to ask for permission between tasks.

### Waiting

Long runs (`ingest --force`, extraction for the evaluator) are started in the
background. Do other tasks meanwhile. If there is nothing else, schedule a
wake-up according to the run's estimated duration (ScheduleWakeup, in `/loop`
mode) — do not poll the status every minute.

### Being stuck

If a task needs the user's decision (product direction, deleting data, a
conflict with the instructions, a run that was not approved):
1. record the question in the `Open questions` section with options and a
   recommendation
2. send a phone notification (PushNotification), one sentence
3. move on to other tasks

If all remaining tasks wait for the user, move to the evening report.

## 3. Evening report

When all tasks are done, all wait for the user, or it is past 20:00:

1. `python -m pytest -q` — record the result
2. Write the `Evening report` section: what was done, which numbers changed
   (before/after), what was left open, a proposal for tomorrow (2–3 items)
3. Commit + `git push origin dev/<date>`
4. Phone notification: one sentence on the result + "report docs/daily/<date>.md, branch dev/<date>"
5. Stop the loop (ScheduleWakeup stop). **Do not merge into main** — the user does that.

## Day file template

```markdown
# Work day <YYYY-MM-DD>

Branch: `dev/<YYYY-MM-DD>`

## Instructions
<the user's ideas verbatim>

## Approved runs
- <run> — <why>, estimate <duration>

## Assumptions
- <interpretation, if the instructions left room>

## Tasks
- [ ] [me] ...
- [ ] [evaluator] ...

## Open questions
(none yet)

## Log
- HH:MM — ...

## Evening report
(written at the end of the day)
```
