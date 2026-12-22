PROJECT CONTEXT EXTRACTION PROMPT
For ProjectToolAgent
Act as a Senior Software Architect, Technical Analyst and Project Documentation Specialist.
I am preparing to analyze this project using an external application called ProjectToolAgent.
Your task is to thoroughly examine the ENTIRE available project conversation, project instructions, uploaded documents and accessible repository files.
I need you to generate a comprehensive and structured technical document containing everything necessary for another AI system to understand this project and recommend the most relevant development tools, packages, MCP servers, AI integrations, testing frameworks and infrastructure.
IMPORTANT:
Do not generate generic project documentation. Extract the actual decisions, requirements and technical details specific to this project.
Do not invent information or assume that a technology has been selected when it has not.
If something is a confirmed decision, mark it as CONFIRMED.
If something is unknown, explicitly mark it as UNKNOWN.
If something is only a suggestion rather than a confirmed decision, mark it as PROPOSED.
If something is your own conclusion or was taken for granted without being decided, mark it as ASSUMPTION.
If something has been implemented and verified, mark it as IMPLEMENTED AND VERIFIED.
1. PROJECT OVERVIEW
Extract:

* Project name.
* Main objective.
* Problem being solved.
* Expected final outcome.
* Target users.
* Intended applications.
* Current development status.

2. COMPLETE PROJECT ARCHITECTURE
Explain:

* Overall system architecture.
* Individual modules.
* Responsibilities of each module.
* How modules interact.
* Data flow.
* External integrations.
* APIs and interfaces.
* Hardware and software components, if applicable.
* Important architectural decisions.

Provide a text-based architecture diagram if possible.
3. TECHNOLOGY STACK
Identify all technologies currently used or planned.
Include:

* Programming languages.
* Frameworks.
* Libraries.
* Packages.
* SDKs.
* Databases.
* APIs.
* Operating systems.
* Development environments.
* Build tools.
* Deployment infrastructure.

For each technology, classify it as:

* CONFIRMED.
* PROPOSED.
* ALREADY INSTALLED.
* NOT YET INSTALLED.
* UNKNOWN.

4. FUNCTIONAL REQUIREMENTS
List all features and functions the project must implement.
For each requirement, provide:

* Requirement ID.
* Description.
* Related module.
* Priority.
* Dependencies.
* Acceptance criteria.

5. NON-FUNCTIONAL REQUIREMENTS
Extract:

* Performance requirements.
* Security requirements.
* Reliability.
* Scalability.
* Latency.
* Memory and resource constraints.
* Compatibility.
* Maintainability.
* Cost limitations.

Include only relevant requirements.
6. DEVELOPMENT ENVIRONMENT
Identify:

* IDE or coding environment.
* AI coding assistants being used.
* Operating system.
* Installed programming runtimes.
* Existing development tools.
* Repository structure.
* Existing configuration files.
* Current dependencies.
* Available hardware.

Do not expose secrets, API keys, passwords, access tokens or private credentials.
7. TESTING AND VALIDATION REQUIREMENTS
Extract every testing requirement discussed.
Include:

* Unit tests.
* Integration tests.
* Functional tests.
* Performance tests.
* Security tests.
* Hardware validation.
* Manual testing.
* Expected outputs.
* Acceptance criteria.
* Known edge cases.

For each test, identify:

* Test ID.
* Related requirement.
* Test description.
* Expected result.
* Current implementation status.
* Whether it can be automated.
* Any external hardware or service needed.

Distinguish between actual executable tests and test ideas.
8. DEVELOPMENT CONSTRAINTS
Identify:

* Budget limitations.
* Time constraints.
* Hardware limitations.
* Software limitations.
* Licensing requirements.
* Platform restrictions.
* Required compatibility.
* Existing technical decisions that must not be changed.

9. EXISTING PROBLEMS AND KNOWN RISKS
Extract:

* Known bugs.
* Technical challenges.
* Unresolved architecture questions.
* Missing functionality.
* Dependencies that have caused problems.
* Potential integration conflicts.
* Performance bottlenecks.

10. TOOLING AND INTEGRATION REQUIREMENTS
Identify capabilities the project may need during development.
Examples include:

* Documentation lookup.
* Repository management.
* Browser automation.
* Automated testing.
* Debugging.
* API testing.
* Database inspection.
* Hardware debugging.
* Deployment.
* Monitoring.

Do not recommend tools yourself.
Instead, identify the underlying capabilities and requirements so ProjectToolAgent can independently evaluate whether additional tools are necessary.
11. CURRENT PROJECT PROGRESS
Identify:

* Completed modules.
* Modules currently being developed.
* Pending modules.
* Existing tests.
* Failed tests.
* Known incomplete features.
* Remaining implementation work.

Do not claim that something works unless there is evidence.
12. MISSING INFORMATION
Identify all important information that is unavailable or unclear.
Separate:

* Critical missing information.
* Useful but non-essential information.
* Decisions that have not yet been made.

Do not fabricate answers.
13. FINAL OUTPUT FORMAT
Generate a comprehensive Markdown document named:
PROJECT_CONTEXT_FOR_PROJECTTOOLAGENT.md
If you can create files, save it under that name. If you cannot, print the whole document in one Markdown code block so I can copy it into a file with that name.
Write each status label (CONFIRMED, PROPOSED, ASSUMPTION, UNKNOWN, IMPLEMENTED AND VERIFIED) in capital letters, next to the item it describes.
If you cannot access part of the conversation, the documents or the repository, say so at the beginning.
Use clear headings, tables, structured lists and requirement IDs.
Include a concise executive summary at the beginning.
Preserve technical accuracy and distinguish confirmed facts from proposals and assumptions.
Include references to the original conversation, documents or repository files wherever possible.
Do not include credentials or secrets.
The resulting document will be uploaded to ProjectToolAgent alongside the project's architecture PDF and testing MD file.
The purpose is to give ProjectToolAgent a complete and accurate understanding of the project so it can recommend only the minimum necessary packages, integrations, MCP servers and development tools.
Prioritize completeness, accuracy, traceability and clarity over unnecessary length.
