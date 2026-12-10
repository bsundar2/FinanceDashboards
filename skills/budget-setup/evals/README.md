# Evaluating the budget-setup skill

Not shipped in the skill's zip. Three layers; run the first on every change,
the second before sharing a new version, the third once with a real person.

## 1. Deterministic (pytest, no agent)

`pytest tests/test_skill_package.py` checks that the bundled builder matches
`src/budget_template.py`, that SKILL.md's flags, default categories and tab
names match what the builder has, that the zip leaves out these evals, and
that `check_artifacts.py` accepts a good workbook and flags bad ones. The
workbook's totals are also recalculated in LibreOffice when it's installed.

## 2. Behavioural (an agent follows the skill; another plays the user)

`scenarios.json` has six personas. For each:

```
python skills/budget-setup/evals/run_eval.py prepare solo-monthly runs/solo-1
```

That unpacks the skill into `runs/solo-1/skill/` and writes `persona.md`
(plus any file the persona owns, like `last_year.csv`). Then:

1. Start the **agent under test** in an empty folder with only
   `runs/solo-1/skill/` available as a skill (and `pip install openpyxl`).
   Its first message is just: "I want to set up a budget." Tell it to save
   what it produces in `runs/solo-1/out/`.
2. Start a second agent with `persona.md` as its instructions and relay
   messages between the two (by hand, or with a small script around your
   agent's headless mode). Save the conversation as
   `runs/solo-1/transcript.txt`.
3. Grade it:

```
python skills/budget-setup/evals/run_eval.py grade runs/solo-1
```

`grade` reports problems it can check by machine: the plan's format, that
the workbook's Settings and categories match what the persona said, that
categories flagged `in_totals = no` are out of totals, the yearly total is
plausible, and that nothing resembling an account number or password was
written (or, for the secrets persona, repeated in the transcript).

The `rubric_for_a_judge` list in its output is for conduct a script can't
see (few questions at a time, total shown before building, a refusal of
secrets). Have a third agent, or a person, score each line pass or fail from
the transcript.

`run_conversation.py <scenario> <run dir>` does steps 1 to 3 for you with the
`claude` CLI in headless mode (two paid API calls per exchange; the agent under
test gets only file edits and python/pip, the persona agent has no tools).
`--baseline` runs the same agent without the skill.

**Baseline.** Run the same personas with no skill and compare. A no-skill agent can't produce the plan CSV the checker looks for, so
compare its transcript and workbook on the rubric rather than on `passed`. If
the plain agent does just as well, the skill adds nothing for that scenario.

**Repeat.** Agent runs vary: run each persona three times and fix steps that
fail twice or more, not one-offs.

## 3. A real person

Give the zip to one person who has never seen the template, and watch them
(or read their transcript). Note where they stall: importing into Google
Sheets, the Expense Log's `My Owed` column, Net Worth percentages. Add a
persona or a SKILL.md line for each gap.

## What this doesn't tell you

That the budget amounts are good advice, or that people keep the sheet up
after a month. Only the real trial shows that.
