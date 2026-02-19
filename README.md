# Systems Foundations

A staff-level systems design curriculum that transforms passive textbook notes into active, interview-ready training. Built for engineers targeting senior/staff roles at companies like Anthropic, OpenAI, Figma, Notion, Meta, Google, Netflix, Spotify, Modal, Baseten, and high-growth startups.

## Philosophy

The core shift: **from "understand concepts" to "reason about trade-offs and design under ambiguity."**

Most systems study resources stop at explaining how things work. This curriculum goes further:

1. **Production Reality over Textbook Theory** — every concept is grounded in how real systems (PostgreSQL, Redis, Kafka, Kubernetes) actually use it, with specific companies and engineering decisions named
2. **Design Under Ambiguity** — open-ended exercises that mirror real interviews, where the first skill is asking the right clarifying questions
3. **Cross-Domain Synthesis** — the ability to connect OS memory management to database buffer pools to LLM KV-cache management is what separates staff-level thinking from mid-level recall
4. **Active Implementation** — build schedulers, WALs, MVCC systems, and RAG pipelines, then understand how they connect to production systems at scale

## Learning Path

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TD
    subgraph "Part 1: Theory Foundations"
        M01[01 Operating Systems]
        M02[02 Networking]
        M03[03 Databases]
        M04[04 Distributed Systems]
    end

    subgraph "Part 2: Modern Systems"
        M05[05 AI/ML Systems]
        M06[06 Observability & Ops]
    end

    subgraph "Part 3: Building Blocks"
        M07[07 Building Blocks]
    end

    subgraph "Part 4: Design Practice"
        M08[08 High-Level Design]
        M09[09 Deep-Dive Exercises]
        M10[10 Low-Level Design]
    end

    subgraph "Part 5: Estimation"
        M11[11 Estimation]
    end

    M01 --> M03
    M01 --> M05
    M02 --> M04
    M03 --> M04
    M01 --> M06
    M02 --> M06
    M03 --> M07
    M04 --> M07
    M05 --> M07
    M06 --> M07
    M07 --> M08
    M07 --> M10
    M01 --> M09
    M02 --> M09
    M03 --> M09
    M04 --> M09
    M11 --> M08
```

**Part 1 → Part 2**: Build foundational theory, then see how it applies to modern AI/ML and operations.
**Part 1 + 2 → Part 3**: Distill theory into reusable building blocks (caching, load balancing, message queues).
**Part 3 + Part 5 → Part 4**: Apply building blocks and estimation skills to design real systems.

## Module Overview

| Module | Part | Name | Type | Est. Time |
|--------|------|------|------|-----------|
| 01 | Foundations | [[part_1_foundations/01_operating_systems/operating_systems\|Operating Systems]] | Theory + Implementation | 4-6 weeks |
| 02 | Foundations | [[part_1_foundations/02_networking/networking\|Networking]] | Theory + Implementation | 3-4 weeks |
| 03 | Foundations | [[part_1_foundations/03_databases/databases\|Databases]] | Theory + Implementation | 4-5 weeks |
| 04 | Foundations | [[part_1_foundations/04_distributed_systems/distributed_systems\|Distributed Systems]] | Theory + Implementation | 4-6 weeks |
| 05 | Modern Systems | [[part_2_modern_systems/05_ai_ml_systems/ai_ml_systems\|AI/ML Systems Engineering]] | Theory + Implementation | 3-4 weeks |
| 06 | Modern Systems | [[part_2_modern_systems/06_observability_operations/observability_operations\|Observability & Operations]] | Theory + Scenarios | 2-3 weeks |
| 07 | Building Blocks | [[part_3_building_blocks/07_building_blocks/building_blocks\|Building Blocks]] | Reference | 2-3 weeks |
| 08 | Design Practice | [[part_4_design_practice/08_high_level_design/high_level_design\|High-Level Design]] | Design Exercises (22) | 6-9 weeks |
| 09 | Design Practice | [[part_4_design_practice/09_deep_dive_exercises/deep_dive_exercises\|Deep-Dive Exercises]] | Analysis Exercises | 3-4 weeks |
| 10 | Design Practice | [[part_4_design_practice/10_low_level_design/low_level_design\|Low-Level Component Design]] | Design Exercises (10) | 3-4 weeks |
| 11 | Estimation | [[part_5_estimation/11_estimation/estimation\|Back-of-Envelope Estimation]] | Drills + Reference | 1-2 weeks |

**Total**: 36-50 weeks at 10-15 hours/week (not meant to be done linearly — see "Where to Start" below).

## Where to Start

### By Experience Level

**Mid-level engineer aiming for senior**
Start with Part 1 sequentially (Modules 01-04). These build on each other. Then move to Module 07 (Building Blocks) and Module 11 (Estimation) before tackling design exercises.

**Senior engineer aiming for staff**
Skim Part 1 module files — focus on the Production Reality and Deep-Dive Questions sections to find gaps. Go deep on Module 05 (AI/ML Systems) if targeting AI companies. Spend most time on Part 4 design exercises.

**Already strong on theory, need interview prep**
Start with Module 11 (Estimation), then Module 07 (Building Blocks), then go straight to Part 4 design exercises. Refer back to Part 1 theory as needed.

### By Goal

**"I want to understand how real systems work"**
Part 1 (foundations) → Part 2 (modern systems) → Module 07 (building blocks). Focus on Production Reality sections and Deep-Dive Questions.

**"I have a systems design interview in 4 weeks"**
Module 11 (Estimation) → Module 07 (Building Blocks) → Module 08 (High-Level Design, pick 6-8 exercises matching your target company type) → Module 10 (Low-Level Design, pick 3-4).

**"I want to work on AI infrastructure"**
Module 01 (OS, focus on memory + concurrency) → Module 03 (Databases, focus on storage engines) → Module 05 (AI/ML Systems, all sections) → Module 08 (exercises 07-09: LLM platform, RAG, Voice AI).

## Preparing for Interviews

### By Company Type

| Company Type | Key Modules | Focus Exercises |
|-------------|-------------|-----------------|
| **AI Labs** (Anthropic, OpenAI) | 01, 03, 05, 07 | LLM Inference Platform, RAG Pipeline, Real-Time Voice AI |
| **AI Infra** (Modal, Baseten) | 01, 04, 05, 06, 07 | LLM Inference Platform, Distributed Task Queue, Feature Flags |
| **Collaboration** (Figma, Notion) | 02, 04, 07 | Figma Multiplayer, Notion Editor, Collaborative Code Editor |
| **Social/Feed** (Meta, Twitter/X) | 03, 04, 07 | Twitter Timeline, Social Graph, Notification System |
| **Infrastructure** (Google, Netflix, Stripe) | 01-04, 06, 07 | CDN, Payment Processing, Video Transcoding, Analytics |
| **High-Growth Startups** | 03, 04, 06, 07 | Task Queue, Feature Flags, Rate Limiting, A/B Testing |

### Interview Format Mapping

- **High-Level System Design** → Module 08 (22 exercises across 6 archetypes + 4 supplementary)
- **Deep-Dive / "Walk me through..."** → Module 09 (16 structured scenarios)
- **Low-Level Component Design** → Module 10 (10 component exercises)
- **Back-of-Envelope Estimation** → Module 11 (19 drills + reference numbers)
- **Debugging / Troubleshooting** → Module 06 + Module 09 Category 3

## Connection to systems-forge

This repository focuses on **systems design** — how to reason about building and operating large-scale systems.

The companion repo [**systems-forge**](https://github.com/yourusername/systems-forge) focuses on **data structures and algorithms** — the building blocks at the code level.

Cross-references appear throughout:
- OS scheduling (Module 01) references red-black trees (systems-forge)
- Database indexing (Module 03) references B+ trees (systems-forge)
- Vector search (Module 05) references HNSW graphs (systems-forge)
- Consistent hashing (Module 07) references hash maps (systems-forge)

## Complementary Resources

**[HelloInterview](https://www.hellointerview.com/)** — A complementary resource for practicing system design interviews with structured feedback. Their guided mock interviews pair well with the design exercises in Module 08, providing a different format (interactive practice vs. self-study deep-dives) for the same core skills. Use HelloInterview for timed practice runs and this curriculum for building the depth of knowledge that makes those practice runs productive.

## Prerequisites

- Comfortable with at least one systems language (Python required; C helpful for Module 01)
- Basic understanding of data structures and algorithms
- Familiarity with Unix/Linux command line
- Python 3.11+ for implementation exercises
- No external libraries needed for core implementations

## Core Textbooks

| Book | Modules | Focus |
|------|---------|-------|
| Operating Systems: Three Easy Pieces (OSTEP) | 01 | Processes, memory, concurrency, persistence |
| TCP/IP Illustrated, Volume 1 | 02 | Network protocols from the ground up |
| Database Internals | 03 | Storage engines, B-trees, LSM trees |
| Designing Data-Intensive Applications (DDIA) | 03, 04, 07 | Distributed data, replication, partitioning |
| Computer Networking: A Top-Down Approach | 02 | Application to physical layer |

## Repository Structure

```
systemsFoundations/
├── part_1_foundations/           # Theory with production reality (rewrite in progress)
│   ├── 01_operating_systems/    # Processes, memory, concurrency, persistence
│   ├── 02_networking/           # Fundamentals, transport, application layer
│   ├── 03_databases/            # Storage engines, indexing, transactions, recovery
│   └── 04_distributed_systems/  # Time, replication, partitioning, consensus, streaming
│
├── part_2_modern_systems/       # New — modern infrastructure
│   ├── 05_ai_ml_systems/        # GPU, training, inference, RAG, agents
│   └── 06_observability_operations/  # Monitoring, tracing, debugging, ops patterns
│
├── part_3_building_blocks/      # Reusable system design components
│   └── 07_building_blocks/      # Load balancing, caching, queues, etc. (10 topics)
│
├── part_4_design_practice/      # The core training ground
│   ├── 08_high_level_design/    # 22 system design exercises
│   ├── 09_deep_dive_exercises/  # "Walk me through...", debugging, analysis
│   └── 10_low_level_design/     # 10 component-level design exercises
│
├── part_5_estimation/           # Back-of-envelope calculations
│   └── 11_estimation/           # Reference numbers + 19 estimation drills
│
├── resources/                   # Reading list, papers, courses
└── solutions/                   # Reference solutions (separate from exercises)
```

## License

Educational use only. All referenced textbooks should be obtained through proper channels.
