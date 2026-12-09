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
| Tool, model, mode |   Copilot (built into Github)   |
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

---

| Field | Fernando Garcia Toro |
|---|---|
| Entry # / date | 7 / Dec 6, 2026 |
| Tool, model, mode | Gemini |
| Slice | Create mock fixture files |
| Development stage | Development and testing |
| Prompt (verbatim or summarized) | We have not heard from the Planning and Governance teams. Our agent contract is attached. Per our agent contract, create mock fixture files for our Builder Agent. |
| What the AI produced | Mock fixture set aligned with Contract V0.1, covering successful execution, strict scope restrictions, zero-repair limits, clarification handling, guardrail enforcement, and negative schema validation. |
| What I verified | Read and reviewed the generated files. |
| What I changed and why | Nothing. |
| Outcome | Accepted. Committed |

---

| Field | Fernando Garcia Toro |
|---|---|
| Entry # / date | 8 / Dec 6, 2026 |
| Tool, model, mode | Gemini |
| Slice | Create mock output fixture files |
| Development stage | Development and integration |
| Prompt (verbatim or summarized) | Create matching downloadable JSON fixtures for the four Builder output envelopes that we will hand off to the Test and Governance teams. |
| What the AI produced | JSON output fixtures for the four Builder output envelopes and a bundled ZIP archive. |
| What I verified | Read and reviewed the generated files. |
| What I changed and why | Nothing. |
| Outcome | Accepted. Committed |

---

| Field | Kimberly Modeste |
|---|---|
| Entry # / date | 9 / Dec 7, 2026 |
| Tool, model, mode | Copilot |
| Slice | Update README |
| Development stage | Documentation |
| Prompt (verbatim or summarized) | Update the README.md file with our updated files. Our team is the Velocity Raptors, so replace mentions of Team 2 with our team name. |
| What the AI produced | An updated README file reflecting the project's updated files and team name. |
| What I verified | Read and reviewed the generated files. |
| What I changed and why | AI continued referencing Contract V0.1 instead of the updated Contract V1.0. Corrected the contract version to accurately reflect the current project. |
| Outcome | Modified. Committed |

---

| Field | Selina Serat |
|---|---|
| Entry # / date | 10 / Dec 7, 2026 |
| Tool, model, mode | ChatGPT |
| Slice | Prepare acceptance-test cases |
| Development stage | Testing and quality assurance |
| Prompt (verbatim or summarized) | Develop eight core acceptance-test cases for the NorthPay Build team's Builder Agent. Cover task validation, human approval, isolated branches, allowed file paths, dependency restrictions, repair feedback, iteration limits, and implementation handoff. Include setup, execution steps, and expected results. Format them as Python pytest placeholders with clear skip reasons until the developers' interfaces are available. |
| What the AI produced | Eight Python pytest acceptance-test placeholders covering approved tasks and isolated branches, invalid task rejection, human approval, scope enforcement, dependency restrictions, repair feedback, repair iteration limits, and successful implementation handoff. Each test included a skip reason pending developer integration. |
| What I verified | Read through the generated test case code. |
| What I changed and why | Added test steps in comments. |
| Outcome | Modified. Committed |

---

| Field | Fernando Garcia Toro |
|---|---|
| Entry # / date | 11 / Dec 8, 2026 |
| Tool, model, mode | Gemini |
| Slice | Draft DFD Level 0 diagram |
| Development stage | Design and architecture |
| Prompt (verbatim or summarized) | Per the project instructions and our agent contract, create our Data Flow Diagram: Level 0 for our Build Agent. |
| What the AI produced | A Level 0 Data Flow Diagram (Context Diagram) for the Builder Agent, formatted using Mermaid. |
| What I verified | Reviewed the generated diagram. |
| What I changed and why | Nothing. |
| Outcome | Accepted. Committed |

---

| Field | Fernando Garcia Toro |
|---|---|
| Entry # / date | 12 / Dec 8, 2026 |
| Tool, model, mode | Gemini |
| Slice | Draft DFD Level 1 diagram |
| Development stage | Design and architecture |
| Prompt (verbatim or summarized) | Per the project instructions, build the balanced Level 1 DFD next to map out the Build Agent's internal processes and repair loop. |
| What the AI produced | A Level 1 Data Flow Diagram that decomposes the Builder Agent into five internal processes and three local data stores. The diagram was designed to balance external entities and boundary flows with the Level 0 DFD using Mermaid syntax. |
| What I verified | Reviewed the generated diagram. |
| What I changed and why | Nothing. |
| Outcome | Accepted. Committed |

---

| Field | Fernando Garcia Toro |
|---|---|
| Entry # / date | 13 / Dec 8, 2026 |
| Tool, model, mode | Gemini |
| Slice | Draft architecture diagram |
| Development stage | Design and architecture |
| Prompt (verbatim or summarized) | Per the project instructions, build Team 2's next required diagram, the Architecture Diagram (Capability View and Technology View), to map each of these processes to our concrete technology stack. |
| What the AI produced | An Architecture Diagram for the Builder Agent containing both the Capability View and Technology View. |
| What I verified | Reviewed the generated diagram. |
| What I changed and why | Nothing. |
| Outcome | Accepted. Committed |

