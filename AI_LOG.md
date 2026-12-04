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

| Field                            | Fernando Garcia Toro |
|------------                      |-----|
| Entry # / date                   | 1 / Nov 30, 9:30 pm  |
| Tool, model, mode                | GitHub Copilot, agent mode (interactive model)|
| Slice                            | Baseline|
| Prompt (verbatim or summarized)  |  |
| What the AI produced     | Initial repository, README file, and folder structure |
| What I verified | Folder structure and accuracy of files |
| What I changed and why | Nothing|
| Outcome | Accepted. Committed.|


---


| Field | Kimberly Modeste |
|---|---|
| Entry # / date | 2 / Nov 20, 2026 |
| Tool, model, mode |    ChatGPT     |
| Slice | E0.3 – Establish the GitHub Project and Backlog |
| Development stage | Project planning |
| Prompt (verbatim or summarized) | Generate user stories, descriptions, and acceptance criteria for the Builder Agent's four primary epics: repository and sandbox tooling, code generation for one task, self-check and repair loop, and scope and diff controls. Follow the Builder Agent's mission, inputs, outputs, and core capabilities specified in the capstone assignment. |
| What the AI produced | Sixteen user stories across the four primary epics, including acceptance criteria, priorities, repository inspection, sandbox isolation, Git operations, task validation, code generation, automated checks, repair mechanisms, scope enforcement, and implementation reporting. It also suggested GitHub issue fields and labels. |
| What I verified | Performed a basic check of the generated output. |
| What I changed and why | Nothing so far. |
| Outcome | Accepted. Committed|

---


| Field | Kimberly Modeste |
|---|---|
| Entry # / date | 3 / Nov 30, 2026 |
| Tool, model, mode |   ChatGPT    |
| Slice | Quality Assurance and Evaluation |
| Development stage | Project planning |
| Prompt (verbatim or summarized) | Please generate some user stories for my quality lead to work on. |
| What the AI produced | Eight user stories for the Quality Lead covering the Definition of Done, testing strategy, task specification validation, sandbox and Git workflow testing, scope enforcement, self-check and repair testing, evaluation metrics, and regression testing. Each story included acceptance criteria and priority levels. |
| What I verified | Checked the files. |
| What I changed and why | Selected the user stories that were most relevant to the project and removed redundant stories. |
| Outcome | Modified. Committed|

---


| Field | Fernando Garcia Toro |
|---|---|
| Entry # / date | 4 / Nov 30, 2026 |
| Tool, model, mode |   ChatGPT   |
| Slice | E0.6 – Initialize Team Repository |
| Development stage | Project initialization and architecture |
| Prompt (verbatim or summarized) | Initialize the Team 2 Builder Agent repository using Python 3.11+ and a contract-first, mock-first architecture. Generate the repository structure, Contract V0.1 schemas, deterministic guardrails, sandbox tooling, mock LLM client, repair loop, CLI harness, test fixtures, automated tests, CI pipeline, README, and architecture documentation. Run Ruff and pytest to verify the generated implementation. |
| What the AI produced | Builder Agent project scaffold, Contract V0.1 schemas, mock-first CLI, sandbox tooling, deterministic guardrails, test fixtures, CI configuration, and documentation. |
| What I verified | Checked the generated files and had Kevin double-check them. |
| What I changed and why | Nothing so far. |
| Outcome | Accepted. Committed |

---


| Field | Selina Serat |
|---|---|
| Entry # / date | 5 / Nov 30, 2026 |
| Tool, model, mode |   ChatGPT     |
| Slice | Definition of Done |
| Development stage | Quality planning |
| Prompt (verbatim or summarized) | Create a concise Definition of Done for the Builder Team covering acceptance criteria, scope restrictions, automated checks, meaningful tests, teammate review, required outputs, documentation, and AI usage logging. Specify that unresolved implementation failures mean a task is not complete, even when the Builder correctly stops and reports them. Use approximately six Markdown checklist items and name the file DEFINITION_OF_DONE.md. |
| What the AI produced | A Definition of Done document containing requirements for implementation and scope, testing and quality, handoff and review, documentation, traceability, and team responsibilities. It also specified that unresolved implementation failures prevent a story from being considered complete. |
| What I verified | Read and reviewed the generated file. |
| What I changed and why | Simplified the generated output to create a more relevant Definition of Done for the project. |
| Outcome | Modified. Committed |

---


| Field | Selina Serat |
|---|---|
| Entry # / date | 6 / Dec 2, 2026 |
| Tool, model, mode |    ChatGPT    |
| Slice | E0.4 – Create V0.1 Contract |
| Development stage | Design and architecture |
| Prompt (verbatim or summarized) | Create a Builder Agent Interface Contract V0.1 for review with the Orchestration team. Define the required input and output fields, data types, validation rules, Builder responsibilities, acceptance criteria, repository references, execution constraints, budgets, artifacts, metrics, and errors. Explain the four result statuses and provide illustrative JSON request and response examples. Include contract-testing requirements and decisions that need cross-team agreement before freezing V1.0. |
| What the AI produced | A draft Builder Agent Interface Contract V0.1 containing input and output specifications, JSON examples, validation rules, Builder responsibilities, result statuses, guardrail requirements, contract-testing requirements, and cross-team agreement and versioning considerations. |
| What I verified | Read and reviewed the generated file. |
| What I changed and why | Nothing. |
| Outcome | Accepted. Committed |
