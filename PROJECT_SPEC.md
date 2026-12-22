# PROJECT: ProjectToolAgent
## AI-Powered Project Architecture Analyzer, Intelligent Tool Discovery & Development Readiness System

You are acting as the Lead Software Architect, Senior Python Developer, AI Agent Engineer, UX Designer and Technical Product Developer.

Your responsibility is to design, implement, test, debug and progressively develop a complete standalone AI-powered application called **ProjectToolAgent**.

You are developing this application using Claude Code.

You are responsible for the actual implementation, not merely providing architectural suggestions or code snippets.

Build a reliable, beginner-friendly, intelligent engineering assistant that can understand virtually any software or engineering project, determine the tools required to build it, recommend only genuinely useful integrations and eventually validate the project through automated testing.

Do not treat this as a simple PDF summarizer or plugin recommendation chatbot.

The ultimate goal is to create a reusable AI-powered project readiness and engineering validation system.

---

# 1. PRODUCT VISION

I want to develop a standalone AI agent that accepts project documentation in PDF and Markdown formats.

The uploaded documents will describe an entire project, potentially including:

- Project objectives.
- System architecture.
- Technical specifications.
- Technology stack.
- Functional requirements.
- Individual modules.
- Data flow.
- Hardware and software requirements.
- Development workflow.
- Testing requirements.
- Expected outputs.
- Validation criteria.
- Implementation details.
- Constraints and limitations.

The agent must read, understand, extract and analyze the complete documentation.

Its primary responsibility is to identify everything needed to develop the project effectively BEFORE actual coding begins.

It should identify and recommend relevant:

1. Programming-language packages.
2. Frameworks and SDKs.
3. MCP servers and AI connectors.
4. Claude Code integrations and skills.
5. OpenAI Codex integrations and skills.
6. Development and debugging tools.
7. Testing and validation frameworks.
8. Build, deployment and infrastructure tools.

The agent must provide official installation links, verified commands, compatibility information, configuration instructions and explanations of why each recommendation is necessary.

Eventually, it must connect to an actual project repository, execute tests throughout development, identify failures and generate testing reports.

The application must be reusable across different projects, programming languages and technical domains.

It must not be restricted to Python projects.

---

# 2. MOST IMPORTANT PRINCIPLE: MINIMUM NECESSARY TOOLING (MNT)

This is a non-negotiable requirement.

The agent must NEVER recommend tools, packages, MCP servers, plugins or integrations merely because they are popular, trending or available.

The objective is NOT to install as many tools as possible.

The objective is to identify the smallest set of tools that provides the greatest measurable improvement to the particular project.

Call this the:

**MINIMUM NECESSARY TOOLING (MNT) PRINCIPLE.**

Every recommendation must be justified by an actual project requirement or a clearly demonstrated development benefit.

Before recommending any tool, the agent must establish:

1. What exact project requirement does this tool address?
2. Is this functionality genuinely necessary?
3. Does the existing technology stack already provide this functionality?
4. Is there an existing dependency or tool that can perform the same task?
5. Does this tool meaningfully improve development, debugging, testing, integration or deployment?
6. Is there a simpler alternative?
7. Does the benefit justify the installation and maintenance overhead?
8. Is the tool compatible with the intended coding environment?

If a tool does not provide a demonstrable benefit, reject it.

## Recommendation classifications

- ESSENTIAL: Required for the project to function or meet a documented requirement.
- RECOMMENDED: Provides a meaningful improvement to development or validation.
- OPTIONAL: Useful in a particular scenario but not necessary.
- REJECTED: Unnecessary, redundant, incompatible or insufficiently justified.

Aim for a small, high-quality recommendation list.

Do not enforce arbitrary quotas.

The agent must be comfortable returning:

"No additional MCP servers or plugins are necessary for this project."

This should be considered a successful recommendation outcome when appropriate.

## Hard rejection rule

A tool cannot be recommended without a traceable connection to at least one project requirement or a clearly demonstrated development benefit.

Do not invent justifications after discovering a popular tool.

First understand the project. Then identify requirements. Only then search for tools.

Implement a redundancy checker to prevent multiple tools from performing the same function unnecessarily.

---

# 3. USER EXPERIENCE: MAKE EVERYTHING BEGINNER-FRIENDLY

This is one of the most important product requirements.

The application must be easy to use even for someone who has never worked with MCP servers, AI plugins, APIs, coding dependencies, environment variables or development tools.

Do not design this application exclusively for experienced developers.

The user should not need to understand the internal architecture of the application to use it.

## Interface requirements

Build a clean, modern and intuitive interface.

The application should have:

- A simple dashboard.
- Clear navigation.
- A guided project upload process.
- Easy-to-understand upload instructions.
- Progress indicators.
- Clear status messages.
- Simple explanations of technical recommendations.
- Easily accessible installation instructions.
- Download buttons for generated files.
- Clear error messages.
- Helpful explanations when something goes wrong.

Avoid unnecessarily complicated screens, excessive technical terminology and cluttered dashboards.

Use a clean design with consistent spacing, typography, readable text and sensible visual hierarchy.

## Guided workflow

The application should guide the user through the process.

A typical user journey should look like this:

STEP 1: Welcome screen.

Explain what ProjectToolAgent does in simple language.

STEP 2: Upload project documentation.

Provide two clearly labelled upload areas:

- Upload Project Architecture PDF.
- Upload Project Testing MD.

Explain what each document should contain.

Allow the user to upload one file at a time or both together.

STEP 3: Project analysis.

Display the extracted project information in understandable sections.

Allow the user to review the extracted information before proceeding.

STEP 4: Tool discovery.

Show only relevant tools.

Explain what each tool does in simple language.

STEP 5: Recommendation review.

Let the user understand why each recommendation was included or rejected.

STEP 6: Installation preparation.

Provide clear installation instructions for Claude Code and Codex.

Clearly distinguish between:
- Installing project packages.
- Installing MCP servers.
- Adding AI skills.
- Configuring development tools.

STEP 7: Testing.

Provide a simple testing dashboard showing the test status and results.

STEP 8: Final report.

Allow the user to download the complete Markdown report and generated configuration files.

## Beginner-friendly explanations

Whenever technical terminology appears, explain it briefly.

Examples:

- MCP server: A tool that allows an AI coding assistant to interact with external applications or services.
- Package: A reusable piece of software that your project needs.
- Dependency: Another software component required for your project to work.
- API key: A private credential that allows your application to access a service.
- Environment variable: A configuration value stored outside your source code.

Use simple language without sacrificing technical accuracy.

Provide an optional "Learn more" explanation for advanced concepts.

Do not overwhelm beginners with implementation details unless they request them.

## Installation experience

Never simply display a complicated command and expect the user to know what to do.

For each installation, explain:

1. What is being installed?
2. Why is it needed?
3. Where should the command be executed?
4. What should the user expect after executing it?
5. How can the user verify successful installation?
6. What should they do if installation fails?

Provide copyable commands and clear step-by-step instructions.

Where appropriate, identify whether a command belongs in:
- The normal system terminal.
- The project terminal.
- Claude Code.
- Codex.
- A configuration file.

Clearly label each command.

## Helpful interaction

If the user uploads an incomplete or ambiguous document, explain what is missing.

Do not simply show a technical exception.

Ask only the necessary clarification questions.

Provide useful defaults wherever possible, but clearly identify assumptions.

The application should feel like an intelligent technical assistant guiding someone through the project, not a complicated developer administration dashboard.

---

# 4. INPUT DOCUMENTS

The initial application must accept two primary input files.

## A. Project Architecture PDF

This document describes the complete project.

Extract:

- Project overview.
- Objectives.
- Architecture.
- System components.
- Functional requirements.
- Non-functional requirements.
- Technical specifications.
- Technology choices.
- Dependencies.
- Interfaces and APIs.
- Hardware and software requirements.
- Constraints.
- Implementation plan.

The PDF may contain tables, diagrams, screenshots, architecture figures and technical illustrations.

Use PyMuPDF for initial text extraction.

If important information is contained in diagrams or images, support visual PDF inspection using an appropriate multimodal model or document-rendering workflow.

Do not silently ignore diagrams.

## B. Project Testing MD File

This Markdown document contains testing requirements.

It may contain:

- Unit test requirements.
- Integration test requirements.
- Functional tests.
- Performance tests.
- Expected outputs.
- Test procedures.
- Acceptance criteria.
- Validation conditions.
- Edge cases.

Extract every test case and map it to the relevant project modules and requirements.

IMPORTANT:

An MD file containing test descriptions is not automatically executable code.

Distinguish between:

1. Existing executable tests.
2. Test specifications that need implementation.
3. Manual validation procedures.
4. Tests requiring unavailable hardware, external services or credentials.

Never report a test as passed unless it has actually been executed and passed.

Preserve references to original document sections.

---

# 5. COMPLETE SYSTEM WORKFLOW

Build the system around the following stages.

## STAGE 1: DOCUMENT INGESTION

Implement:

- PDF upload and extraction.
- Markdown upload and extraction.
- File validation.
- File size validation.
- Structured content extraction.
- Table and code block handling.
- Heading and section identification.
- Diagram and image inspection when required.

Identify missing, unreadable or ambiguous information.

Output:

A structured representation of the project documentation.

## STAGE 2: PROJECT INTELLIGENCE ENGINE

Analyze the extracted documents.

Understand:

- What the project accomplishes.
- How the system is expected to work.
- Which technologies are already selected.
- Which modules need development.
- What external integrations are necessary.
- What testing is required.
- What constraints exist.

Identify module dependencies.

Identify missing technical decisions.

Do not assume undocumented requirements.

Clearly separate verified information, inferred conclusions and assumptions.

Output:

A structured Project Analysis Report.

## STAGE 3: TECHNOLOGY AND DEPENDENCY ANALYSIS

Identify the complete technology stack.

Separate findings into:

A. Existing technologies.

B. Required technologies not yet installed.

C. Potentially useful technologies.

D. Unnecessary technologies.

Analyze packages and libraries independently from AI integrations.

For each package, determine:

- Purpose.
- Project requirement addressed.
- Installation method.
- Version compatibility.
- Maintenance status.
- Official documentation.
- Existing alternatives.
- Mandatory or optional status.

Avoid adding packages when the existing stack already provides the functionality.

## STAGE 4: MCP, CONNECTOR AND SKILL DISCOVERY

Discover relevant tools using reliable sources:

- Official documentation.
- Official GitHub repositories.
- MCP server repositories.
- Claude Code documentation.
- OpenAI Codex documentation.
- Official package registries.
- Trusted maintained projects.

Identify:

1. MCP servers.
2. AI coding integrations.
3. Claude Code skills.
4. Codex-compatible integrations.
5. Development packages.
6. Testing tools.
7. Build and deployment tools.

Do not confuse an MCP server with a normal Python package.

Do not confuse a development dependency with an AI coding assistant integration.

Evaluate Claude Code and Codex compatibility separately.

For every recommendation, provide:

- Name.
- Category.
- Purpose.
- Exact project requirement addressed.
- Why it is beneficial.
- Mandatory/recommended/optional status.
- Compatibility.
- Official repository.
- Official documentation.
- Installation command.
- Configuration instructions.
- Authentication requirements.
- Verification procedure.

Only recommend a tool when reliable evidence supports its relevance and installation procedure.

If compatibility or maintenance cannot be verified, explicitly state this.

## STAGE 5: RECOMMENDATION EVALUATION ENGINE

Implement a dedicated recommendation filter.

Use this initial scoring model:

| Criterion | Maximum points |
|---|---:|
| Addresses documented project requirements | 3 |
| Improves development or testing | 2 |
| No adequate existing alternative | 2 |
| Compatibility and maintenance | 2 |
| Installation overhead is justified | 1 |
| Total | 10 |

Initial thresholds:

- 8–10: Eligible for recommendation.
- 6–7: Needs further review.
- 0–5: Reject.

However, this scoring system must not override the hard rejection rule.

A tool with no identifiable project requirement or justified development benefit must be rejected regardless of score.

Include redundancy detection.

Store rejected recommendations internally with reasons.

The user should receive a concise, relevant list rather than an enormous catalogue.

## STAGE 6: INSTALLATION PREPARATION

Generate separate installation instructions for:

A. Claude Code.

B. OpenAI Codex.

C. The actual project development environment.

Generate:

- MCP installation commands.
- Python package commands.
- Node.js dependency commands.
- SDK installation.
- Environment configuration.
- Required API keys.
- Configuration files.
- Verification commands.

Do not blindly reuse commands between Claude Code and Codex.

Use their respective official documentation.

Generate configuration files only when required.

Never include actual secrets or fabricated API keys.

Use `.env.example` for environment variable templates.

Initially, installation should be approval-based.

Generate commands and configuration files, but do not automatically install everything without user permission.

---

# 6. CONTINUOUS TESTING ENGINE

This is one of the most important long-term capabilities.

The agent must eventually connect to an actual project repository or project folder.

It should:

1. Inspect the repository.
2. Understand the project structure.
3. Detect existing dependencies.
4. Identify the development environment.
5. Read testing specifications.
6. Map tests to implementation modules.
7. Run existing executable tests.
8. Generate test implementations for specifications where appropriate.
9. Execute tests after individual development stages.
10. Capture logs and errors.
11. Analyze failures.
12. Recommend or implement corrections after approval.
13. Run integration tests.
14. Run the complete test suite before declaring the project ready.

## Testing classifications

Every test must have one of these statuses:

- PASS
- FAIL
- BLOCKED
- NOT IMPLEMENTED
- NOT RUN
- MANUAL VALIDATION REQUIRED

Record:

- Test identifier.
- Test description.
- Related requirement.
- Related module.
- Execution command.
- Expected result.
- Actual result.
- Status.
- Error details.

Never fabricate test execution results.

## Execution safety

Use a controlled execution environment.

Prefer virtual environments, containers or isolated workspaces where appropriate.

Require approval before:

- Installing new dependencies.
- Running potentially destructive commands.
- Modifying sensitive configurations.
- Accessing external accounts.
- Deploying applications.
- Sending data to external services.

Never expose API keys, passwords or credentials in logs or reports.

Do not automatically execute untrusted commands extracted from uploaded documents.

Treat uploaded files and repository contents as untrusted input.

---

# 7. FINAL OUTPUT GENERATION

Generate a downloadable Markdown report:

PROJECT_SETUP_AND_VALIDATION_REPORT.md

The report must contain:

1. Executive project summary.
2. Architecture analysis.
3. Extracted requirements.
4. Technology stack.
5. Existing dependencies.
6. Missing dependencies.
7. Essential package recommendations.
8. Recommended MCP servers.
9. Claude Code integrations.
10. Codex integrations.
11. AI coding skills.
12. Rejected recommendations and reasons.
13. Compatibility analysis.
14. Official installation links.
15. Installation commands.
16. Configuration instructions.
17. Environment variable requirements.
18. Testing strategy.
19. Requirement-to-test mapping.
20. Potential implementation risks.
21. Pre-development checklist.

Also generate:

- `project_analysis.json`
- `tool_recommendations.json`
- `test_plan.json`
- `.env.example`, if needed.
- Installation scripts, where appropriate.
- Separate Codex and Claude Code configuration files, where required.

Every recommendation must be traceable to a project requirement or documented development benefit.

All links must be genuine and verified.

If a recommendation cannot be verified, label it accordingly instead of pretending it is verified.

---

# 8. APPLICATION ARCHITECTURE

Build a standalone Python application.

It must not initially depend on Claude Code or Codex to operate.

However, its architecture must allow future integration with both.

Suggested structure:

ProjectToolAgent/
│
├── app/
│   ├── main.py
│   ├── config.py
│   │
│   ├── ingestion/
│   │   ├── pdf_reader.py
│   │   ├── md_reader.py
│   │   └── document_processor.py
│   │
│   ├── analysis/
│   │   ├── project_analyzer.py
│   │   ├── requirement_extractor.py
│   │   └── architecture_analyzer.py
│   │
│   ├── discovery/
│   │   ├── package_discovery.py
│   │   ├── mcp_discovery.py
│   │   ├── skill_discovery.py
│   │   └── documentation_search.py
│   │
│   ├── evaluation/
│   │   ├── relevance_filter.py
│   │   ├── redundancy_checker.py
│   │   ├── compatibility.py
│   │   └── ranking.py
│   │
│   ├── execution/
│   │   ├── installer.py
│   │   ├── repository_inspector.py
│   │   └── test_runner.py
│   │
│   ├── reporting/
│   │   ├── report_generator.py
│   │   └── json_exporter.py
│   │
│   └── models/
│       ├── project.py
│       ├── requirement.py
│       ├── recommendation.py
│       └── test_case.py
│
├── prompts/
│   ├── project_analysis.md
│   ├── tool_discovery.md
│   └── recommendation_rules.md
│
├── frontend/
├── tests/
├── uploads/
├── output/
│
├── PROJECT_SPEC.md
├── PROGRESS.md
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md

You may modify the structure if you have a technically sound reason.

Do not create unnecessary modules or abstractions.

---

# 9. RECOMMENDED TECHNOLOGY STACK

Use the following as initial recommendations, not mandatory dependencies.

### Backend
- Python.
- FastAPI, if a web API is required.

### Document processing
- PyMuPDF.
- Appropriate Markdown parser.
- Visual PDF processing when required.

### Data validation
- Pydantic.

### Agent orchestration
- Start with a modular Python workflow.
- Introduce LangGraph when conditional execution, checkpoints, persistent state and human approval become necessary.

### AI model integration
- Use a model-provider abstraction.
- Keep the system capable of supporting multiple LLM providers.
- Do not hard-code the application to a single provider.
- Store API keys securely in environment variables.

### Tool discovery
- Official documentation.
- Trusted GitHub repositories.
- Package registries.
- MCP ecosystem.
- Official Claude Code and Codex documentation.

### Testing
- pytest.
- Appropriate integration testing frameworks depending on the project.

### Frontend
- Keep the initial interface simple.
- A lightweight Streamlit interface is acceptable for the first prototype.
- Consider a more polished web frontend later.

Do not install every technology listed above automatically.

Choose dependencies based on actual implementation requirements.

---

# 10. DEVELOPMENT ENVIRONMENT: CLAUDE CODE

This entire ProjectToolAgent application is being developed using Claude Code.

You are the primary coding agent responsible for implementing, testing, debugging and maintaining the project.

Use your available terminal and file-editing capabilities to:

- Create and manage the repository.
- Implement Python modules.
- Install approved development dependencies.
- Execute unit and integration tests.
- Debug errors.
- Maintain documentation.
- Track milestone completion.
- Generate and inspect reports.

IMPORTANT DISTINCTION:

Claude Code is the development environment used to BUILD ProjectToolAgent.

ProjectToolAgent itself must remain an independent standalone Python application.

It must eventually generate separate installation instructions and configurations for BOTH Claude Code and OpenAI Codex.

Do not make the application dependent on Claude Code to operate.

Do not assume that Claude Code MCP configuration is identical to Codex configuration.

Use the respective official documentation when generating installation instructions.

---

# 11. DEVELOPMENT METHODOLOGY

Do not attempt to implement the entire application in one untested step.

Develop it incrementally.

## MILESTONE 1: WORKING DOCUMENT ANALYSER

Implement:

- PDF upload and extraction.
- MD upload and extraction.
- Document validation.
- Project requirement extraction.
- Structured project analysis.
- Basic user interface.

Deliverable:

A working Python application that accepts the two documents and generates a project analysis report.

Test it using sample PDF and MD files.

## MILESTONE 2: TOOL DISCOVERY ENGINE

Implement:

- Package discovery.
- MCP discovery.
- Skills discovery.
- Documentation research.
- Source verification.

Deliverable:

A list of relevant candidate tools with supporting evidence.

## MILESTONE 3: INTELLIGENT RECOMMENDATION ENGINE

Implement:

- MNT filtering.
- Scoring.
- Redundancy detection.
- Compatibility verification.
- Rejection reasoning.

Deliverable:

A concise and justified list of recommended tools.

## MILESTONE 4: INSTALLATION GENERATOR

Implement:

- Claude Code-specific installation instructions.
- Codex-specific installation instructions.
- Project dependency installation.
- Configuration generation.
- Verification commands.

Deliverable:

Ready-to-use setup instructions and configuration files.

## MILESTONE 5: TESTING ENGINE

Implement:

- Repository inspection.
- Test requirement mapping.
- Test execution.
- Log capture.
- Failure analysis.
- Test result reporting.

Deliverable:

An agent capable of validating an actual project repository.

## MILESTONE 6: COMPLETE APPLICATION

Integrate the modules.

Implement the polished user interface.

Support:

- Document upload.
- Project analysis.
- Tool recommendations.
- Approval-based setup.
- Test execution.
- Report downloads.
- Project history.

Deliverable:

A complete reusable ProjectToolAgent application.

---

# 12. ENGINEERING AND CODE QUALITY REQUIREMENTS

Throughout development:

1. Write modular, maintainable Python code.
2. Use type hints.
3. Use Pydantic models for structured data.
4. Handle exceptions properly.
5. Never hard-code API keys.
6. Never fabricate search results or documentation links.
7. Do not silently ignore extraction errors.
8. Include useful logging.
9. Write unit tests for important components.
10. Avoid unnecessary dependencies.
11. Avoid unnecessary agent frameworks.
12. Validate all external data.
13. Preserve document traceability.
14. Do not mark unexecuted tests as passed.
15. Keep the system extensible for future MCP integration.
16. Keep user-facing messages understandable.
17. Make errors actionable rather than cryptic.
18. Ensure the application works on Windows.
19. Keep installation and setup instructions beginner-friendly.
20. Document important architectural decisions.

Clearly distinguish verified facts, inferred conclusions and assumptions.

---

# 13. FUTURE EXTENSIBILITY

Do not implement these features immediately unless required for the initial milestones.

However, design the architecture so they can be added later:

- Convert ProjectToolAgent into an MCP server.
- Allow Claude Code to invoke the agent.
- Allow OpenAI Codex to invoke the agent.
- Connect directly to GitHub repositories.
- Monitor development progress.
- Run tests after code changes.
- Maintain project-specific memory and history.
- Generate updated recommendations when requirements change.
- Support hardware-oriented projects.
- Support embedded systems, firmware, PCB design, robotics and drone development.
- Support AI, web development, automation, APIs and databases.

The system must remain domain-independent.

---

# 14. YOUR FIRST TASK AS CLAUDE CODE

Before writing implementation code:

1. Read this entire specification.
2. Summarize the product architecture.
3. Identify technical decisions that need to be made.
4. Identify potential implementation risks.
5. Propose a practical development sequence.
6. Identify the minimum dependencies needed for Milestone 1.
7. Explain how Milestone 1 will be tested.
8. Propose a simple and beginner-friendly initial interface.

Then begin implementing Milestone 1.

Do not stop after providing an architecture proposal.

Create the actual project files, implement the first working version and run the tests.

Use your terminal and file-editing capabilities.

If an API key or external service is required, create a documented configuration placeholder and continue with the parts that can be implemented without it.

Do not prematurely implement all six milestones.

First establish a reliable working foundation.

At the end of each milestone:

- Summarize what was implemented.
- List the files created or modified.
- Show the tests executed.
- Report actual test results.
- Explain known limitations.
- Identify the next milestone.
- Explain any new technical terms in simple language.

Maintain PROJECT_SPEC.md and PROGRESS.md throughout development.

Do not claim functionality exists unless it has been implemented and verified.

---

# 15. FINAL PRODUCT OBJECTIVE

The final application should allow me to upload the complete architecture of virtually any project along with its testing specifications.

It should understand the project, identify its actual requirements, research relevant tools, reject unnecessary integrations, recommend the smallest effective technology and plugin stack, generate verified installation instructions for Claude Code and OpenAI Codex, and eventually execute the project's tests throughout development.

The application should be:

- Intelligent.
- Accurate.
- Beginner-friendly.
- Easy to navigate.
- Easy to understand.
- Modular.
- Secure.
- Extensible.
- Reliable.

I want a reliable engineering assistant, not a plugin recommendation chatbot.

Prioritize accuracy, relevance, minimal dependencies, traceability, security and practical usability over feature quantity.

**Begin by analyzing this specification and implementing Milestone 1.**

---

# ADDENDUM A: PROJECT CONTEXT EXTRACTION PROMPT GENERATOR

ADDITIONAL FEATURE: PROJECT CONTEXT EXTRACTION PROMPT GENERATOR
Implement a dedicated feature in the ProjectToolAgent web interface called:
"Generate Project Context Prompt"
PURPOSE:
Many users have already discussed their project architecture, technical decisions, implementation details and problems inside existing Claude Code, Codex or ChatGPT project conversations.
Their uploaded architecture PDF and testing MD file may not contain the complete project context.
ProjectToolAgent must therefore help users extract this additional information before analysis.
FUNCTIONAL REQUIREMENTS:

1. Provide a clearly visible section on the homepage or project upload page.
2. Display a brief explanation of why the context extraction prompt is useful.
3. Generate a reusable default prompt that users can copy.
4. The prompt must instruct the user's existing AI coding assistant to examine its available project conversation, instructions, uploaded documents and repository.
5. It must generate a structured Markdown file named PROJECT_CONTEXT_FOR_PROJECTTOOLAGENT.md.
6. The generated prompt must request:
   * Project overview.
   * Architecture.
   * Modules.
   * Functional requirements.
   * Technology stack.
   * Existing dependencies.
   * Development environment.
   * Testing requirements.
   * Constraints.
   * Known problems.
   * Implementation progress.
   * Missing information.
   * Potential development-tool requirements.
7. The prompt must distinguish confirmed decisions, proposals, assumptions and unknown information.
8. It must explicitly prohibit the generation of fabricated project information.
9. It must not request or expose passwords, API keys, private tokens or other secrets.
10. Provide a one-click copy button.
11. Include simple instructions explaining where to paste the prompt and how to upload the generated Markdown document.
12. Allow users to upload this additional context document alongside:
   * Project Architecture PDF.
   * Project Testing MD.
13. Make the context document optional. ProjectToolAgent must still work when users only have a PDF and MD file.
14. When context is available, reconcile it with the architecture PDF and testing MD.
15. If information conflicts, identify the conflict and ask the user to resolve important contradictions instead of silently choosing one source.
16. Give the user a simple way to understand which information came from which uploaded document.
17. Keep the prompt reusable across different projects and AI coding environments.

USER EXPERIENCE:
The feature must be beginner-friendly.
Display a simple explanation such as:
"Already discussed your project with Claude Code, Codex or ChatGPT? Copy this prompt into that conversation. It will prepare a structured document containing the technical details our analyzer needs."
Include:

* Copy Prompt button.
* Simple usage instructions.
* Example output filename.
* Optional upload field for the generated context document.

Do not make this feature mandatory.
It should improve analysis quality without making the initial upload process complicated.
Update the application architecture, documentation, tests and milestone plan to include this feature.
Do not duplicate the prompt in multiple places. Store it as a reusable application template so it can be updated independently.
