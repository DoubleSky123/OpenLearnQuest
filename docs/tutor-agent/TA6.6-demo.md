# Try the TA6.6 path by hand

For whoever tests the learning map, the questions that find a starting point, and the learning profile (TA6.6 Phases B, C and D). You play four made-up learners in a real browser, once in Group A and once in Group B.

It takes one command. It runs on this computer only, uses two databases of its own, and calls no model. Your settings, your database and its accounts are not touched.

The questions, rules and words are drafts that no teacher has reviewed. This is for testing, not for students.

## Start

You need PostgreSQL running on this computer (the one in `backend/.env`), the project's Python environment, and `npm install` done once in `frontend/`. Then, in PowerShell:

```powershell
cd backend
..\venv\Scripts\python.exe ta66_demo.py start
```

Wait for the two addresses:

| Group | Page | Who chooses what Mira does |
|---|---|---|
| A | http://localhost:5181 | The fixed rules. This group never uses a model |
| B | http://localhost:5182 | The AI planner. The model is off here, so the rules step in for it |

Leave the window open. **Ctrl+C stops everything.** To start one group only, add `--group A` or `--group B`.

In a second window, print what to click for each learner:

```powershell
..\venv\Scripts\python.exe ta66_demo.py clicks
```

## The four learners

They exist in both groups, with the password `demo-learner`. Sign in, choose **Singly Linked List**, and you are on the learning map. Stay on Stress-Free.

Each group keeps its own sign-in, so you can have both pages open side by side.

| | Email | What to do | What you should see |
|---|---|---|---|
| 1. Beginner | beginner@demo.example.com | Find my starting point. Click the two wrong answers | The questions stop after two. "Needs practice" holds two topics. Unit 1 is suggested |
| 2. Intermediate | intermediate@demo.example.com | Question 3 (D2) wrong, question 4 (D2a) right, the rest right | Ten questions. "Moving a pointer or changing an arrow" is under "Worth checking", not "Demonstrated here". Unit 1 is suggested |
| 3. Advanced | advanced@demo.example.com | Everything right | Nine questions. Only "Demonstrated here" and "Not assessed" hold topics. Unit 5 is suggested |
| 4. Direct | direct@demo.example.com | Do not open the questions. Scroll to Unit 5 and press Start | The lesson opens at once. There is no profile and no suggestion |

After the profile, press **View my learning plan**, open a unit, and work on a few questions.

### Worth trying on the way

- **Empty groups.** In the profiles of learners 1 and 3, a group without topics has a title and one neutral line. It says nothing about the learner.
- **Another unit than the suggested one.** It opens without an argument.
- **Leaving work.** With a question on screen, go back and open another unit. The page asks first and says what will happen.
- **Refresh, Back, two tabs.** Nothing is lost, and no second question appears.
- **"Not sure", Skip, and ending early.** Each gets its own words in the profile.
- **A narrow window**, about the width of a phone.

## Start over

```powershell
..\venv\Scripts\python.exe ta66_demo.py reset --group A --learner 2    # one learner
..\venv\Scripts\python.exe ta66_demo.py reset                          # all four, both groups
```

Then reload the page. `reset` knows only these four accounts, in these two databases. It cannot reach any other account.

## When you are done

Press Ctrl+C. There is nothing to restore: the settings below were given to these servers only and end with them. `backend/.env` was never changed.

To delete the two databases as well (`openlearnquest_demo_a` and `openlearnquest_demo_b`), stop the demo and run:

```powershell
..\venv\Scripts\python.exe ta66_demo.py remove
```

## What works without a model

| What | Without a model | Needs a real model |
|---|---|---|
| Map, questions, profile, suggestion, reset | Everything, the same in both groups | |
| Grading, the board, animations, hints, progress | Everything | |
| Group A's lessons | Everything. This is how Group A always works | |
| Group B's lessons | The lesson works. The rules decide, and each time this is on record as a stand-in for the planner | Which step Mira chooses, and her own words after an answer or a question |
| Questions typed to Mira | A prepared reply | Group B's own answer to what was typed |
| Competitive mode and its chat | Lessons yes, chat no. Not part of this test | The old chat |

To see how Group B behaves while Mira "thinks", start with `--stand-in`:

```powershell
..\venv\Scripts\python.exe ta66_demo.py start --group B --stand-in
```

A small program then answers in place of the model, after a short wait. The timing and the checks are the real ones. **The words are not a model's**, so do not judge Mira's teaching by them.

There is no option for a real model here, on purpose. That costs money and needs its own approval first. The way to do it is `/teaching-evaluation`.

## What the command sets

Only for the servers it starts:

| Setting | Value | Why |
|---|---|---|
| `TUTOR_AGENT_MODE` | `on` | Lessons with Mira |
| `TUTOR_AGENT_PLACEMENT` | `first` | The questions that find a starting point |
| `TUTOR_AGENT_MAP` | `open` | Any unit can be opened |
| `TUTOR_AGENT_POLICY` | `rule` (A), `agent_memory` (B) | The group a new learner gets |
| `TUTOR_AGENT_MODEL` | `off`, or `on` for B with `--stand-in` | No real model either way |
| `UNLOCK_ALL_UNITS_FOR` | empty | Units open because of the map, not a test account |

The study, the starting-point lab, Quinn and question generation are off. The API key is replaced by a word that is no key.

## If something is wrong

- **"Port … is in use"**: a demo is running in another window. Stop that one.
- **"DATABASE_URL points at …"**: the demo refuses a database that is not on this computer.
- **The page signs you out after `remove`**: the account was deleted with its database. Start again and sign in.
- **A problem in the product**: note the group, the learner, the unit and what you clicked. `reset` deletes that learner's record, so write it down first.
