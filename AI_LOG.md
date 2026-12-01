AI usage log.

Template:

| Field                            | Your entry (example from a Track A student)|
|------------                      |-----|
| Entry # / date                   |   4 / Oct 21, 7:40 pm  |
| Tool, model, mode                | GitHub Copilot, agent mode (auto model)|
| Slice                            | Slice 3: domain rule validate_schedule()|
| Prompt (verbatim or summarized)  | Pasted the contract and three boundary examples (44, 45, 46 minutes) from requirements.md. Asked for the function and tests only, no new dependencies,only files in /src/orders.  |
| What the AI produced     | The function and four tests. It called datetime.now() directly and also added a helper module I did not request. |
| What I verified | Ran pytest (all passed, but tests used the real clock). Read the full diff. Mutation check: changed 45 to 44 in the rule and a test failed, as expected. |
| What I changed and why | Injected a clock parameter so tests are deterministic. Deleted the unrequested helper module (scope creep).|
| Outcome | Modified, then accepted. Committed as “Add 45-minute lead-time rule (AI-assisted, clock injected)”.|

*** Start of Entries ***

| Field                            | My entry|
|------------                      |-----|
| Entry # / date                   | 1 / Nov 30, 9:30 pm  |
| Tool, model, mode                | GitHub Copilot, agent mode (interactive model)|
| Slice                            | Baseline|
| Prompt (verbatim or summarized)  |  |
| What the AI produced     | Initial repository, README file, and folder structure |
| What I verified | Folder structure and accuracy of files |
| What I changed and why | Nothing|
| Outcome | Accepted. Committed.|