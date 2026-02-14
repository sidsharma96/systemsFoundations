# CLAUDE.md

## Project Overview
Restructuring a systems study repo into a staff-level engineering training system.
See SPEC.md for the full specification.

## IMPORTANT
All markdowns should be compatible with Obsidian formats for viewing, reading, linking and navigating around

## File Naming Convention
- NEVER use `README.md` for module content files (only the root repo README.md is allowed)
- Module content files use descriptive names matching their topic: `processes.md`, `replication.md`, `consensus.md`
- The filename should match the directory name (e.g., `01_processes/processes.md`, `02_replication/replication.md`)
- Building block files use numeric prefix: `01_load_balancing.md`, `02_caching.md`
- Part-level overview files are named `overview.md`
- Module-level index files match the module topic: `operating_systems.md`, `databases.md`, `ai_ml_systems.md`

## CRITICAL: Two Types of Exercises

### Type 1: Implementation Exercises (Part 1 — theory modules)
These are Python/C code files where the learner implements something.
- Exercise files are STUBS ONLY — signatures, type hints, docstrings, HINT comments
- Every method body: raise NotImplementedError("YOUR IMPLEMENTATION HERE")
- Test files: FULLY IMPLEMENTED (define the spec the learner must pass)
- NEVER put solution code in exercise files

### Type 2: Design/Analysis Exercises (Parts 4, 5 — design practice)
These are MARKDOWN files with open-ended design problems.
- Include: brief, requirements, design sections with interviewer follow-ups, trade-offs
- Include: evaluation rubric + key insights (5-6 critical points)
- Key insights go in a SEPARATE collapsible section at the bottom
- NO full solutions (design problems are open-ended)
- These ARE fully written by Claude Code (they're the learning material, not stubs)

## Content Structure (Theory Modules)
Every theory module content file must have ALL of these sections:
1. What Is It?
2. How It Works (with diagrams — Mermaid + ASCII art)
3. Production Reality (CRITICAL — bridge textbook to real systems, name specific companies/systems)
4. Complexity / Performance Summary
5. Connections to Other Modules (explicit cross-references)
6. Deep-Dive Questions (5-8 open-ended, with brief "strong answer touches on" notes)
7. Textbook References (specific chapters in OSTEP, DDIA, Database Internals, TCP/IP Illustrated)
8. Exercises (description + system design connection)

## Content Structure (Building Blocks — Module 07)
Each building block file must have:
1. What It Is
2. When to Use It
3. How It Works (with diagrams)
4. Implementation Patterns
5. Scale Characteristics (what breaks at 10/1K/100K/1M RPS)
6. Trade-offs and Anti-patterns
7. Real-World Examples
8. Appears In Design Exercises (forward references to Module 08)

## Design Exercise Structure (Module 08)
Each design exercise must have:
1. Brief (deliberately vague)
2. Before You Begin (prompts for clarifying questions)
3. Requirements (functional + non-functional)
4. Scale Parameters
5. Design Sections (4-6 sections, each with interviewer follow-ups)
6. Key Trade-offs
7. Evaluation Rubric (checklist)
8. Key Insights (5-6 critical points — in collapsible section)
9. Connections (theory modules, building blocks, related exercises, systems-forge)

## Quality Standards
- Production Reality sections must name specific systems (PostgreSQL, Redis, Kafka, not "some databases")
- Deep-dive questions must require synthesis across domains, not recall
- Cross-module connections must be bidirectional (if A references B, B should reference A)
- Mermaid diagrams for architecture, ASCII art for data structure state
- Implementation exercises connect to system design ("This is what Kafka does at scale")
- Design exercises have realistic scale parameters based on real companies
- All markdown files should be compatible with Obsidian markdown standards for viewing, reading and linking

## Code Style (for implementation exercises)
- Python 3.11+ with type hints
- pytest for testing
- Stubs have detailed docstrings, type hints, and HINT comments
- No external libraries for core implementations
