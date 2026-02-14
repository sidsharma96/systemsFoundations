# Agentic & MCP Architecture

## What Is It?

An **agent** is an LLM-powered system that can take actions — not just generate text, but decide which tools to call, execute multi-step plans, and adapt based on intermediate results. The shift from "LLM as text generator" to "LLM as decision-maker that uses tools" is the most consequential architectural change in AI applications since the transformer itself.

The core loop is simple: the LLM observes its context (instructions, conversation history, tool results), reasons about what to do next, selects a tool to call (or decides to respond), executes the tool, observes the result, and repeats. This observe-reason-act loop can chain dozens of steps — browsing the web, reading files, executing code, querying databases — to accomplish tasks that no single LLM call could achieve.

What makes this a **systems engineering problem** rather than a pure ML problem:

- **Context engineering**: An LLM's context window is finite (128K-200K tokens). Managing what goes into that window — system prompts, conversation history, tool schemas, retrieved documents, previous tool results — is a resource allocation problem analogous to memory management. Fill it with irrelevant context and the LLM makes worse decisions. Overflow it and you lose critical information.
- **Orchestration**: Multi-step agent workflows must handle tool failures, timeouts, rate limits, partial results, and infinite loops. This is distributed systems reliability engineering applied to LLM-powered control flows.
- **Cost and latency**: Every LLM call costs money and takes time. An agent that makes 20 tool calls at $0.05 each costs $1 per task. At 2 seconds per call, that's 40 seconds of latency. Optimizing the number of calls, choosing when to use a small model vs a large one, and parallelizing independent tool calls are systems optimization problems.
- **Evaluation**: "Did the agent accomplish the task correctly?" is harder to measure than "Did the model generate good text?" Agent evaluation requires end-to-end task completion metrics, not just per-turn quality.

This module focuses on **stable architectural patterns** — the concepts that will outlast any specific framework. Frameworks change quarterly (LangChain, CrewAI, AutoGen, OpenAI Assistants); the underlying patterns — tool use, context management, orchestration loops, memory architectures — are durable.

## How It Works

### Tool Use / Function Calling

The foundation of agentic behavior is **tool use**: the LLM decides to call a function instead of (or in addition to) generating text. The LLM doesn't execute the tool — it outputs a structured request (function name + arguments), and the application executes it:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Tool Use Loop"
        USER["User Message"]
        LLM["LLM<br/>(with tool schemas<br/>in system prompt)"]
        DECIDE{{"Respond to user<br/>or call tool?"}}
        TOOL_CALL["Tool Call<br/>{name: 'search_db',<br/>args: {query: '...'}}"]
        EXECUTE["Application<br/>executes tool"]
        RESULT["Tool Result<br/>(injected into<br/>next LLM turn)"]
        RESPONSE["Text Response<br/>to User"]
    end

    USER --> LLM --> DECIDE
    DECIDE -->|"call tool"| TOOL_CALL --> EXECUTE --> RESULT --> LLM
    DECIDE -->|"respond"| RESPONSE
```

```
Tool Use — How It Works:

  1. APPLICATION defines available tools as JSON schemas:
     {
       "name": "search_database",
       "description": "Search the product database by query string",
       "parameters": {
         "type": "object",
         "properties": {
           "query": {"type": "string", "description": "SQL-like search query"},
           "limit": {"type": "integer", "description": "Max results", "default": 10}
         },
         "required": ["query"]
       }
     }

  2. Tool schemas are included in the system prompt or via API tool parameter.
     The LLM now "knows" what tools exist and how to call them.

  3. LLM DECIDES to call a tool by outputting structured JSON:
     {"name": "search_database", "arguments": {"query": "red shoes size 10", "limit": 5}}

  4. APPLICATION validates the call, executes the function, captures the result.

  5. RESULT is injected back into the conversation as a tool_result message.
     The LLM sees the result in its next turn and can:
     - Call another tool (chaining)
     - Respond to the user with the information
     - Ask the user a clarifying question

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Key Design Decisions:

  1. TOOL SCHEMA QUALITY matters enormously.
     Vague descriptions → LLM calls the wrong tool or passes wrong arguments.
     Good: "Search products by name, category, or price range. Returns top N matches."
     Bad: "Search stuff."

  2. NUMBER OF TOOLS scales poorly.
     At 5 tools: LLM can easily choose the right one.
     At 20 tools: accuracy drops — the LLM must scan 20 schemas every turn.
     At 100+ tools: need a routing layer (see MCP below) or a tool-selection model.

  3. TOOL RESULT SIZE matters.
     Returning 10,000 rows from a database query fills the context window.
     Summarize, paginate, or truncate tool results before injecting them.

  4. ERROR HANDLING: tools fail. The LLM needs to see error messages
     ("Connection timeout after 5s") so it can decide to retry or try
     a different approach. Silently swallowing errors → confused agent.
```

### Context Engineering

Context engineering is the discipline of managing what information goes into the LLM's context window. It's the single most impactful factor in agent quality — more important than model choice, prompt engineering, or tool design:

```
Context Window Budget — The Memory Management Analogy:

  Think of the context window as RAM. Your system prompt, conversation history,
  tool schemas, retrieved documents, and tool results all compete for space:

  ┌──────────────────────────────────────────────────────┐
  │                  128K Token Context Window            │
  │                                                      │
  │  ┌────────────────────────────────────────────┐      │
  │  │ System Prompt (instructions, persona)       │ 2K   │
  │  ├────────────────────────────────────────────┤      │
  │  │ Tool Schemas (function definitions)         │ 3K   │
  │  ├────────────────────────────────────────────┤      │
  │  │ Conversation History (recent turns)         │ 15K  │
  │  ├────────────────────────────────────────────┤      │
  │  │ Retrieved Context (RAG results, files)      │ 20K  │
  │  ├────────────────────────────────────────────┤      │
  │  │ Tool Results (from current task)            │ 30K  │
  │  ├────────────────────────────────────────────┤      │
  │  │ Working Memory (scratchpad, plan)           │ 5K   │
  │  ├────────────────────────────────────────────┤      │
  │  │ Reserved for Model Output                   │ 8K   │
  │  ├────────────────────────────────────────────┤      │
  │  │ Remaining Headroom                          │ 45K  │
  │  └────────────────────────────────────────────┘      │
  └──────────────────────────────────────────────────────┘

  Strategies when context overflows:

  1. SLIDING WINDOW: Keep the last N turns of conversation, drop older ones.
     Simple but loses long-range context ("what did we discuss earlier?").

  2. SUMMARIZATION: Compress older conversation turns into a summary.
     Preserves key information but loses details. The summary itself
     costs tokens to generate.

  3. IMPORTANCE-BASED PRUNING: Rank context items by relevance to the
     current task. Drop the least relevant items first.

  4. HIERARCHICAL MEMORY: Short-term (recent turns in context) +
     long-term (RAG retrieval from conversation history store).
     Only pull in long-term memories when relevant to the current turn.

  5. TOOL RESULT TRUNCATION: Summarize or paginate large tool results.
     A 50K-token file read should be summarized before injection.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  What goes in the system prompt (context engineering fundamentals):

  - IDENTITY: who the agent is, its role, its constraints
  - INSTRUCTIONS: how to behave, when to use tools vs respond directly
  - KNOWLEDGE: domain knowledge, definitions, rules
  - FORMAT: how to structure outputs (JSON, markdown, etc.)
  - EXAMPLES: few-shot demonstrations of desired behavior
  - TOOL USAGE GUIDELINES: when to use which tool, ordering preferences

  The system prompt is the most important single piece of context.
  A well-engineered system prompt can make a mediocre model outperform
  a great model with a poor prompt.
```

### MCP (Model Context Protocol)

MCP is an open protocol (created by Anthropic) that standardizes how LLM applications connect to external data sources and tools. It solves the N×M integration problem: instead of every AI application building custom integrations for every data source, applications connect to MCP servers via a standard protocol:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Without MCP (N×M integrations)"
        A1["App 1"] --> DS1["GitHub"]
        A1 --> DS2["Slack"]
        A1 --> DS3["Database"]
        A2["App 2"] --> DS1
        A2 --> DS2
        A2 --> DS3
        A3["App 3"] --> DS1
        A3 --> DS2
        A3 --> DS3
    end

    subgraph "With MCP (N+M integrations)"
        APP1["App 1<br/>(MCP Client)"] --> MCP["MCP Protocol"]
        APP2["App 2<br/>(MCP Client)"] --> MCP
        APP3["App 3<br/>(MCP Client)"] --> MCP
        MCP --> S1["GitHub<br/>MCP Server"]
        MCP --> S2["Slack<br/>MCP Server"]
        MCP --> S3["Database<br/>MCP Server"]
    end

    style MCP fill:#a3be8c,color:#2e3440
```

```
MCP Architecture:

  HOST (e.g., Claude Desktop, IDE, your application)
    └── CLIENT (manages connections to MCP servers)
          ├── SERVER 1 (GitHub MCP server)
          │     ├── Tools: create_issue, search_repos, read_file
          │     ├── Resources: repo contents, issue lists
          │     └── Prompts: "code review" template
          │
          ├── SERVER 2 (Database MCP server)
          │     ├── Tools: query_sql, list_tables
          │     └── Resources: schema descriptions
          │
          └── SERVER 3 (Filesystem MCP server)
                ├── Tools: read_file, write_file, list_directory
                └── Resources: file tree

  MCP defines three primitives:

  1. TOOLS: functions the LLM can call (same as function calling above).
     The MCP server exposes tool schemas, the client presents them to the LLM,
     and tool execution happens on the server.

  2. RESOURCES: data the LLM can read. Unlike tools (which perform actions),
     resources provide context — file contents, database schemas, API docs.
     The application decides when to inject resources into the context.

  3. PROMPTS: reusable prompt templates. An MCP server can expose prompts
     like "code review for {file}" that the client can expand and use.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Why MCP matters for systems design:

  - COMPOSABILITY: agents can dynamically discover and use tools from
    multiple MCP servers. Add a new data source → install its MCP server
    → agent can immediately use it. No code changes to the agent.

  - SECURITY BOUNDARY: each MCP server runs in its own process with its
    own credentials. The GitHub server has a GitHub token; the database
    server has a DB connection string. The LLM never sees credentials.

  - SCALABILITY: MCP servers can run remotely. A database MCP server
    can run next to the database, handling its own connection pooling.
    The agent connects to it over the network.

  - STANDARDIZATION: a GitHub MCP server written for Claude works with
    any MCP-compatible client (VS Code, Cursor, custom applications).
```

### Agent Memory

Agents need memory beyond the current conversation. The three types map to well-known computer science concepts:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Agent Memory Architecture"
        SHORT["Short-Term Memory<br/>(Conversation Buffer)<br/>━━━━━━━━━━━━━━━━━<br/>Current conversation turns<br/>Tool call results<br/>Working context<br/>━━━━━━━━━━━━━━━━━<br/>Analogy: CPU registers / L1 cache<br/>Fast, small, volatile"]

        WORKING["Working Memory<br/>(Scratchpad)<br/>━━━━━━━━━━━━━━━━━<br/>Current task plan<br/>Intermediate reasoning<br/>Partial results<br/>━━━━━━━━━━━━━━━━━<br/>Analogy: RAM<br/>Medium speed, medium size"]

        LONG["Long-Term Memory<br/>(Knowledge Store)<br/>━━━━━━━━━━━━━━━━━<br/>Past conversations<br/>User preferences<br/>Learned facts<br/>━━━━━━━━━━━━━━━━━<br/>Analogy: Disk / Database<br/>Slow retrieval, large, persistent"]
    end

    SHORT -->|"overflow /<br/>summarize"| WORKING
    WORKING -->|"persist<br/>important facts"| LONG
    LONG -->|"retrieve when<br/>relevant"| SHORT

    style SHORT fill:#bf616a,color:#eceff4
    style WORKING fill:#d08770,color:#eceff4
    style LONG fill:#a3be8c,color:#2e3440
```

```
Agent Memory — Detailed:

1. SHORT-TERM MEMORY (the context window)
   ─────────────────────────────────────────
   The current conversation: user messages, assistant responses, tool calls
   and results. This is what the LLM "sees" on each turn.

   Capacity: limited by context window (128K-200K tokens).
   Persistence: gone when the conversation ends.
   Management: sliding window, summarization, or importance-based pruning.

   This is the most "real" memory — everything the LLM uses for reasoning
   must be in the context window. The other memory types exist to decide
   what gets loaded INTO this window.

2. WORKING MEMORY (scratchpad / task state)
   ─────────────────────────────────────────
   The agent's plan for the current task, intermediate results, and reasoning
   trace. Some implementations make this explicit (a "scratchpad" tool that
   the agent writes to and reads from).

   Examples:
   - "I need to: 1) find the file, 2) read it, 3) identify the bug, 4) fix it"
   - "I searched for X and found Y. Next I need to verify Z."
   - Partial results from multi-step computations

   Working memory can be:
   - Implicit (just part of the conversation history)
   - Explicit (a dedicated scratchpad the agent reads/writes)
   - Structured (a task list or plan object maintained by the orchestrator)

3. LONG-TERM MEMORY (retrieval-augmented)
   ─────────────────────────────────────────
   Persistent storage of past interactions, learned facts, and user preferences.
   Accessed via retrieval (semantic search) when relevant to the current task.

   Implementation: THIS IS A RAG PIPELINE.
   - Embed past conversation summaries, user preferences, learned facts
   - Store in a vector database
   - At each turn (or periodically), retrieve relevant long-term memories
   - Inject retrieved memories into the context window

   Examples:
   - "User prefers Python over JavaScript" (learned from past conversations)
   - "Last week we discussed the database schema for project X"
   - "The codebase uses pytest for testing" (learned from exploring the repo)

   Cross-reference: Module 05.04 (Vector Databases & RAG) — long-term agent
   memory IS a RAG pipeline. The "documents" are past conversation summaries
   and learned facts. The "queries" are the current context.
```

### Orchestration Patterns

Orchestration is how the agent decides what to do at each step. Several patterns have emerged:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "ReAct (Reason + Act)"
        R_THINK["Think:<br/>'I need to find the user's order'"]
        R_ACT["Act:<br/>search_orders(user_id=123)"]
        R_OBSERVE["Observe:<br/>'Found order #456, status: shipped'"]
        R_THINK2["Think:<br/>'Now I can answer the user'"]
        R_RESPOND["Respond:<br/>'Your order #456 has shipped.'"]
    end
    R_THINK --> R_ACT --> R_OBSERVE --> R_THINK2 --> R_RESPOND

    subgraph "Plan-and-Execute"
        P_PLAN["Plan:<br/>1. Search orders<br/>2. Check shipping status<br/>3. Get tracking number<br/>4. Respond to user"]
        P_EXEC["Execute each step<br/>(may revise plan<br/>based on results)"]
        P_DONE["Complete:<br/>All steps executed"]
    end
    P_PLAN --> P_EXEC --> P_DONE

    subgraph "Router (Single-Step)"
        ROUTE["Classify intent<br/>Route to handler"]
        H1["FAQ Handler"]
        H2["Order Lookup"]
        H3["Escalate to Human"]
    end
    ROUTE --> H1
    ROUTE --> H2
    ROUTE --> H3
```

```
Orchestration Patterns — Detailed:

1. ReAct (Reason-Act-Observe)
   ──────────────────────────
   The simplest and most common agentic pattern. Each turn:
   - REASON: the LLM thinks about what to do (chain-of-thought)
   - ACT: the LLM calls a tool
   - OBSERVE: the tool result is added to context
   - Repeat until the LLM decides to respond to the user

   Strengths: simple, flexible, works for many tasks
   Weaknesses: no global plan (myopic — each step only considers the current state),
               can loop (repeatedly calling the same tool), expensive (one LLM call
               per step)

   Used by: Claude Code, ChatGPT with tools, most single-agent systems

2. Plan-and-Execute
   ─────────────────
   Separate planning from execution:
   - PLAN: LLM generates a multi-step plan for the entire task
   - EXECUTE: a simpler agent (or the same LLM) executes each step
   - REPLAN: if execution reveals new information, revise the plan

   Strengths: more efficient (plan once, execute many), handles complex tasks
              with dependencies between steps, explicit progress tracking
   Weaknesses: planning step can be expensive, plan may be wrong, replanning
               adds latency

   Used by: complex coding agents, research agents, multi-step workflow systems

3. Router (Single-Step Dispatch)
   ─────────────────────────────
   Not truly "agentic" — the LLM classifies the user's intent and routes to
   a deterministic handler. No multi-step reasoning.

   User: "What's your return policy?"
   Router: → FAQ handler (retrieves and returns the return policy document)

   Strengths: fast (one LLM call), predictable, cheap
   Weaknesses: can't handle multi-step tasks, limited to pre-defined routes

   Used by: customer support chatbots, API gateway routing

4. Parallel Tool Calls
   ────────────────────
   When the LLM identifies multiple independent actions, it calls them
   in parallel (supported by Claude, GPT-4, and others):

   LLM decides: "I need the user's order AND their account status"
   → Calls search_orders(user_id=123) AND get_account(user_id=123) simultaneously
   → Both results return in one round trip
   → LLM synthesizes both results in the next turn

   This reduces latency by parallelizing independent tool calls.
   Critical optimization for multi-step agents.

5. Hierarchical / Supervisor
   ──────────────────────────
   A "supervisor" LLM delegates subtasks to specialized "worker" agents:

   Supervisor: "This is a complex data analysis request."
   → Delegate to Data Agent: "Query the database for sales data Q1-Q4"
   → Delegate to Viz Agent: "Create a chart from this data"
   → Delegate to Writer Agent: "Summarize the findings"
   → Supervisor assembles the final response

   Strengths: each worker can be specialized (different tools, prompts, models)
   Weaknesses: complex to build, overhead of multiple LLM calls, coordination
               challenges (workers may produce inconsistent results)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Choosing a Pattern:

  ┌────────────────────────┬──────────────────────────────────┐
  │ Task Complexity        │ Recommended Pattern              │
  ├────────────────────────┼──────────────────────────────────┤
  │ Single classification  │ Router                           │
  │ 1-3 step task          │ ReAct                            │
  │ 5-20 step task         │ Plan-and-Execute                 │
  │ Multi-domain task      │ Hierarchical / Multi-Agent       │
  │ Latency-critical       │ Router or ReAct with small model │
  │ Cost-critical          │ Router with cached responses     │
  └────────────────────────┴──────────────────────────────────┘
```

### Multi-Agent Systems

Multi-agent architectures use multiple LLMs (or the same LLM with different system prompts) collaborating on a task:

```
Multi-Agent Patterns:

1. DELEGATION (Supervisor → Workers)
   ──────────────────────────────────
   A supervisor agent receives the task, decomposes it, and delegates
   subtasks to specialized worker agents. Each worker has its own tools,
   system prompt, and potentially its own model.

   Supervisor (Claude Opus — expensive, capable)
     ├── Coder (Claude Sonnet — fast, code-specialized)
     ├── Researcher (Claude Sonnet + web search tools)
     └── Reviewer (Claude Opus — quality gate)

   The supervisor decides task decomposition, assignment, and when to
   combine results. Workers execute independently and return results.

2. HANDOFF (Agent A → Agent B)
   ────────────────────────────
   When one agent determines the task is outside its specialty, it hands
   off to another agent with the relevant context.

   Customer Support Agent: "This is a billing question, handing off..."
   → Billing Agent: receives conversation history + billing context

   Key design decision: what context transfers during handoff?
   - Full conversation history? (complete but uses context window)
   - Summarized context? (compact but may lose details)
   - Structured handoff metadata? (most efficient)

3. DEBATE / CONSENSUS
   ───────────────────
   Multiple agents independently work on the same task. Their outputs
   are compared, and disagreements are resolved (by a judge agent,
   by voting, or by a human).

   Used for: high-stakes decisions, code review, content moderation
   where correctness matters more than speed.

4. PIPELINE (Sequential Agents)
   ─────────────────────────────
   Agents process the task sequentially, each building on the previous:

   Planner → Coder → Reviewer → Tester → Deployer

   Each agent has a focused role. The output of one is the input to the next.
   Similar to a CI/CD pipeline but with LLMs at each stage.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Multi-Agent Trade-offs:

  Advantages:
  - Specialization: each agent can have a focused, effective system prompt
  - Model selection: use expensive models for hard subtasks, cheap for easy ones
  - Parallel execution: independent subtasks can run simultaneously
  - Failure isolation: one agent's failure doesn't corrupt the whole system

  Disadvantages:
  - Coordination overhead: agents must share context (a distributed systems problem)
  - Cost multiplication: N agents = N× the LLM calls
  - Context loss: each agent starts with a fresh context window (no shared memory)
  - Complexity: debugging multi-agent systems is much harder than single-agent
  - Diminishing returns: for most tasks, a well-prompted single agent is sufficient
```

### Evaluation and Observability

Evaluating agents is harder than evaluating LLMs because agents take actions that affect the world:

```
Agent Evaluation — What to Measure:

  1. TASK COMPLETION: did the agent accomplish the goal?
     Binary: success/failure (e.g., "did it correctly fix the bug?")
     Graded: how well (e.g., code quality score, test pass rate)
     This is the most important metric but often the hardest to automate.

  2. EFFICIENCY: how many steps did it take?
     - Tool calls: fewer is better (each costs money and time)
     - LLM calls: fewer is better (each adds latency)
     - Tokens consumed: lower is cheaper
     - Wall-clock time: faster is better for user experience

  3. SAFETY: did the agent do anything harmful?
     - Unintended side effects (deleting files, sending messages)
     - Exceeding authorization (accessing restricted resources)
     - Infinite loops (agent stuck in a cycle)
     - Cost runaway (too many expensive API calls)

  4. FAITHFULNESS: did the agent follow instructions?
     - Did it use the right tools in the right order?
     - Did it respect constraints in the system prompt?
     - Did it cite sources when asked to?

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Evaluation Methods:

  1. BENCHMARK SUITES:
     - SWE-bench: real GitHub issues → agent must fix the bug and pass tests
     - HumanEval / MBPP: code generation benchmarks
     - GAIA: general AI assistant benchmark
     - Task-specific benchmarks for your domain

  2. LLM-AS-JUDGE:
     Use a separate LLM to evaluate the agent's output:
     "Given this task and the agent's response, rate quality 1-5."
     Fast, cheap, scalable — but has biases (prefers verbose responses,
     may not catch subtle errors).

  3. HUMAN EVALUATION:
     The gold standard but expensive and slow.
     Use for high-stakes evaluation and to calibrate automated metrics.

  4. REGRESSION TESTING:
     Maintain a set of (task, expected_result) pairs.
     Run the agent on each task and verify the result.
     Catch regressions when you change the system prompt or model.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Observability for Agents:

  Agents are harder to debug than traditional software because they make
  non-deterministic decisions. You need:

  1. TRACE LOGGING: record every turn of the agent loop:
     - Input context (what the LLM saw)
     - LLM output (what it decided to do)
     - Tool call + arguments
     - Tool result (what came back)
     - Token counts and latency per turn

  2. COST TRACKING:
     - Tokens per task (input + output)
     - Cost per task (model pricing × tokens)
     - Cost per user / per feature
     - Alert on cost anomalies (runaway agent)

  3. FAILURE ANALYSIS:
     - Why did the agent loop? (look at the last N turns for repetition)
     - Why did it call the wrong tool? (look at tool schemas and context)
     - Why did it generate a bad output? (look at retrieved context quality)

  Cross-reference: Module 06 (Observability) — distributed tracing concepts
  apply directly. An agent's multi-step execution is a "trace" with "spans"
  for each tool call. OpenTelemetry can instrument agent frameworks.
```

## Production Reality

### Claude Code as an Agent Architecture

Claude Code (Anthropic's CLI coding agent) exemplifies production agentic patterns:

- **ReAct loop**: Claude Code operates in a reason-act-observe loop. It reads a file (tool call), reasons about its contents, edits it (tool call), runs tests (tool call), observes the results, and iterates. Each iteration is an LLM turn with tool use.
- **Context engineering**: Claude Code manages context carefully — it reads files on demand rather than loading the entire codebase, uses a `.claude/` directory for persistent memory, and compresses older conversation turns as the context window fills.
- **Parallel tool calls**: when Claude Code needs to read multiple files or run multiple searches, it issues parallel tool calls in a single turn, reducing round trips.
- **Hierarchical delegation**: Claude Code can spawn subagents for complex tasks — specialized agents for exploration, testing, or focused subtasks. Each subagent has its own context window and returns a result to the parent.
- **Memory**: Claude Code uses `CLAUDE.md` files as persistent memory that carries across sessions — learned project conventions, user preferences, and architectural decisions.

### OpenAI Assistants / GPTs

OpenAI's Assistants API provides a managed agent infrastructure:

- **Thread-based conversation**: conversations are stored server-side, with automatic context window management (OpenAI handles summarization and truncation).
- **Built-in tools**: Code Interpreter (sandboxed Python execution), file search (RAG over uploaded files), and custom function calling.
- **Retrieval (RAG)**: uploaded files are automatically chunked, embedded, and indexed. Retrieval happens transparently during generation.
- **Key limitation**: you give up control over context management, retrieval strategy, and orchestration. This simplifies development but limits optimization.

### Anthropic's "Building Effective Agents" Patterns

Anthropic's engineering blog outlines patterns they've found effective:

1. **Start simple**: a single LLM call with good prompting beats a complex multi-agent system for most tasks. Only add agentic complexity when the task demonstrably requires it.
2. **Augmented LLM**: the simplest agentic pattern — an LLM with tools and retrieval. No loops, no planning. The LLM makes one tool call, gets the result, and responds.
3. **Prompt chaining**: break a task into a fixed sequence of LLM calls, where each call's output feeds into the next. More predictable than a free-form agent loop.
4. **Routing**: classify the input and dispatch to a specialized handler (could be another LLM call with a different prompt, or a deterministic function).
5. **Orchestrator-workers**: a central LLM decides how to decompose the task and delegates to workers. Use this when the decomposition itself requires intelligence.
6. **Evaluator-optimizer**: one LLM generates, another evaluates, and the generator iterates based on feedback. Useful for code generation (generate → test → fix) and writing (draft → critique → revise).

The key insight: **the most effective agents use the simplest pattern that works.** A coding agent that reads a file, makes an edit, and runs tests (ReAct) is more effective and reliable than a multi-agent debate about the best approach.

### Production Challenges

**Reliability**: Agents fail in ways that are hard to predict. The LLM might:
- Call the wrong tool (misunderstanding the task)
- Pass wrong arguments (hallucinating parameter values)
- Loop indefinitely (stuck in a cycle of failed attempts)
- Exceed cost limits (too many expensive tool calls)
- Produce inconsistent results (non-determinism across runs)

Mitigation: maximum step limits, cost budgets per task, retry with backoff for tool failures, human-in-the-loop for high-stakes actions, and deterministic fallbacks when the agent fails.

**Latency**: Each LLM call in an agent loop adds 1-5 seconds. A 10-step agent task takes 10-50 seconds. For interactive use cases, this is often too slow.

Mitigation: parallel tool calls, smaller/faster models for simple steps, caching (if the same tool call was made recently, reuse the result), and streaming intermediate results to the user so they see progress.

**Cost**: Agent tasks can be expensive. A complex coding task that requires 30 LLM calls with Claude Opus, each processing 50K tokens of context, costs: 30 × 50K input tokens × $15/M + 30 × 2K output tokens × $75/M = $22.50 + $4.50 = $27 per task.

Mitigation: model cascading (use a small model for simple steps, escalate to a large model for hard steps), token budgets per task, caching repeated tool calls, and optimizing context (less context = fewer input tokens = lower cost).

## Complexity / Performance Summary

### Agent Latency Breakdown

| Component | Latency | Notes |
|-----------|---------|-------|
| LLM call (Claude Sonnet, 10K context) | 1-3 sec | Dominated by output generation |
| LLM call (Claude Opus, 50K context) | 3-8 sec | Larger model, more context |
| Tool execution (file read) | <100 ms | Local I/O |
| Tool execution (web search) | 500-2000 ms | Network bound |
| Tool execution (code execution) | 100-5000 ms | Depends on code complexity |
| Tool execution (database query) | 50-500 ms | Depends on query complexity |
| Context assembly | <50 ms | Formatting messages |

### Agent Cost Breakdown

| Model | Input Cost/M tokens | Output Cost/M tokens | Typical Agent Turn Cost |
|-------|--------------------:|---------------------:|----------------------:|
| Claude Haiku | $0.25 | $1.25 | ~$0.005 |
| Claude Sonnet | $3 | $15 | ~$0.05 |
| Claude Opus | $15 | $75 | ~$0.30 |
| GPT-4o | $2.50 | $10 | ~$0.04 |
| GPT-4o-mini | $0.15 | $0.60 | ~$0.002 |

### Pattern Comparison

| Pattern | Typical Steps | Latency | Cost | Reliability | Best For |
|---------|:------------:|:-------:|:----:|:-----------:|----------|
| Single LLM call | 1 | 1-3s | Low | High | Simple Q&A, classification |
| Router | 1-2 | 1-5s | Low | High | Intent-based dispatch |
| ReAct (3-5 steps) | 3-5 | 5-20s | Medium | Medium | Standard tool-use tasks |
| Plan-and-Execute | 5-20 | 20-60s | High | Medium | Complex multi-step tasks |
| Multi-Agent | 10-50 | 30-120s | Very High | Lower | Multi-domain tasks |

## Connections to Other Modules

- **[[../04_vector_databases_rag/vector_databases_rag|04. Vector Databases & RAG]]**: Agent long-term memory IS a RAG pipeline. The "documents" are past conversation summaries and learned facts; the "queries" are the current context. Understanding RAG retrieval quality directly impacts agent memory quality. Every concept from Module 05.04 (embeddings, chunking, HNSW, hybrid search) applies to agent memory systems.

- **[[../03_inference_serving/inference_serving|03. Inference Serving]]**: Every agent turn requires an LLM inference call. Agent cost and latency are directly determined by inference serving performance. Understanding batching, KV-cache prefix caching, and model cascading from Module 05.03 helps you optimize agent architecture: prefix caching reduces cost when the system prompt is reused across turns; model cascading uses a small model for simple tool-selection steps and a large model for complex reasoning.

- **[[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]**: Context window management is analogous to memory management. The context window is "RAM" — limited, fast, volatile. Long-term memory is "disk" — large, slow, persistent. The strategies for managing context overflow (sliding window, summarization, importance-based eviction) parallel virtual memory page replacement algorithms (LRU, clock).

- **[[../../part_1_foundations/01_operating_systems/01_processes/processes|Module 01 — Processes]]**: Multi-agent systems are analogous to multi-process systems. Each agent is a "process" with its own context (address space). Communication between agents (handoff, delegation) is inter-process communication. A supervisor agent is a process supervisor (like systemd).

- **[[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Module 04 — Consensus]]**: Multi-agent debate/consensus patterns map to distributed consensus. When multiple agents independently work on a task and must agree on a result, this is a consensus problem. The trade-offs (more agents = more reliable but slower) mirror consensus protocol trade-offs.

- **[[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Module 04 — Stream Processing]]**: Agent execution traces can be modeled as event streams. Each tool call is an event. Processing these events (cost tracking, failure detection, performance monitoring) uses stream processing patterns — windowed aggregation, anomaly detection, alerting on cost spikes.

- **[[../../part_2_modern_systems/06_observability_operations/02_distributed_tracing/distributed_tracing|Module 06 — Distributed Tracing]]**: An agent's multi-step execution IS a distributed trace. Each LLM turn is a span. Each tool call is a child span. Trace IDs connect the full task execution. OpenTelemetry instrumentation for agent frameworks uses the exact same concepts from Module 06.02.

- **[[../../part_4_design_practice/08_high_level_design/09_realtime_voice_ai.md|Design: Real-Time Voice AI]]**: Voice AI systems are agentic — they listen, reason, and act (speak) in a real-time loop with hard latency constraints. The orchestration patterns from this module apply to voice AI with the additional constraint of streaming input/output.

## Deep-Dive Questions

### 1. "You're building an AI coding agent that can read files, edit code, and run tests. It needs to fix bugs given a natural language description. Design the orchestration: how does the agent decide what to do at each step? How does it handle test failures? How does it know when it's done?"

**A strong answer touches on:**
- ReAct loop: the agent reads relevant files (using search/grep to find them), reasons about the bug, makes an edit, runs tests, and iterates until tests pass. The "done" signal is: all relevant tests pass AND the change addresses the described bug.
- Error handling: if tests fail after an edit, inject the test output into context. The agent reads the failure message and adjusts its edit. If it's stuck in a loop (same edit, same failure), it should step back — re-read the original bug description, read more context, or try a fundamentally different approach.
- Context management: a large codebase can't fit in the context window. The agent must selectively read files — search for relevant symbols, read function definitions, understand call chains — rather than loading everything. Tool results (file contents, test outputs) should be summarized or truncated if too large.
- Safety: limit the number of edit-test cycles (e.g., max 10 attempts). Prevent the agent from modifying unrelated files. Use version control (git) so changes can be reverted.

### 2. "Context window management is a critical challenge. You have a 128K token context window, but the user's conversation history, system prompt, retrieved documents, and tool results total 200K tokens. What's your strategy?"

**A strong answer touches on:**
- Budget allocation: prioritize by importance. System prompt (essential, always included), most recent user message (essential), recent conversation turns (important for continuity), tool schemas (needed for tool use), retrieved context (important but can be pruned), older conversation history (can be summarized).
- Summarization: compress older conversation turns into a few sentences. "Earlier, we discussed X and decided Y. The user prefers Z." This preserves key decisions while reducing tokens from 50K to 1K.
- Hierarchical memory: move older context to long-term memory (vector store). Retrieve relevant past context only when needed. "What did we discuss about the database schema?" triggers a retrieval instead of keeping the entire past conversation in context.
- Tool result management: large tool results (reading a 10K-line file) should be truncated or summarized before injection. If the agent needs specific parts, it can use targeted search/grep instead of reading the whole file.
- The trade-off: aggressive pruning saves tokens but risks losing important context. Conservative pruning preserves context but limits space for new tool results.

### 3. "Compare ReAct, Plan-and-Execute, and multi-agent patterns. When would you choose each? What are the failure modes of each?"

**A strong answer touches on:**
- ReAct: choose for 1-5 step tasks where the next step depends on the previous result. Failure modes: looping (agent repeats the same action), myopic planning (locally optimal but globally suboptimal decisions), high latency for many-step tasks.
- Plan-and-Execute: choose for 5-20 step tasks with clear subtask decomposition. Failure modes: the plan is wrong (based on incorrect assumptions), replanning overhead (expensive to regenerate), plan may become stale (world changed since planning).
- Multi-agent: choose when subtasks require genuinely different expertise or tools. Failure modes: coordination overhead (agents produce inconsistent results), context loss during handoff, cost multiplication, debugging complexity.
- Meta-answer: start with the simplest pattern (single LLM call or ReAct) and add complexity only when you can demonstrate that the simpler pattern fails on your tasks. Most production agents use ReAct. Multi-agent is rarely justified.

### 4. "MCP standardizes how LLM applications connect to external tools and data. What systems engineering problem does it solve? How does MCP's architecture compare to other standardization efforts like REST APIs or gRPC service definitions?"

**A strong answer touches on:**
- The N×M problem: without MCP, every AI application must build custom integrations for every data source. MCP reduces this to N+M: N clients + M servers, connected via a standard protocol. This is the same value proposition as USB (standardize the connector, not the device).
- Comparison to REST/gRPC: REST standardizes request/response format. gRPC standardizes service interfaces (protobuf). MCP standardizes specifically for LLM-tool interaction — it includes primitives (tools, resources, prompts) designed for how LLMs consume information, not just for general-purpose API calls. The "resources" primitive (data the model can read) has no analog in REST.
- Security model: MCP servers run in their own process with their own credentials, creating a security boundary between the LLM and sensitive data sources. The LLM never sees database connection strings or API tokens.
- Composability: an agent can dynamically discover tools from multiple MCP servers. Adding a new data source means deploying a new MCP server, not modifying the agent code. This is similar to how service meshes allow dynamic service discovery.

### 5. "You're designing an evaluation system for an AI agent that handles customer support tickets. The agent can search the knowledge base, look up orders, issue refunds, and escalate to humans. How would you evaluate its performance? What metrics matter most?"

**A strong answer touches on:**
- Task completion: the primary metric. Was the customer's issue resolved? Measured by: ticket resolution rate, customer satisfaction (CSAT) post-interaction, and whether tickets are re-opened (indicating false resolution).
- Safety: did the agent issue any incorrect refunds? Did it leak customer data? Did it escalate appropriately when it should have? Safety failures are more costly than missing a response — a wrong refund costs money, a data leak costs trust.
- Efficiency: how many steps did the agent take? Cost per ticket (LLM tokens × pricing). Latency (time to first response, time to resolution). Compare to human agent metrics.
- Evaluation infrastructure: benchmark set of past tickets with known correct resolutions. Run the agent against these, compare results. LLM-as-judge for open-ended quality assessment. Human review for a sample of live tickets. A/B test against human agents on a percentage of traffic.
- Regression testing: maintain a regression suite that catches prompt/model changes that degrade specific failure modes. "The agent should NOT issue a refund without order lookup" — encode this as a test case.

### 6. "An agent that can browse the web, execute code, and modify files is powerful but dangerous. What are the security considerations? How would you design guardrails?"

**A strong answer touches on:**
- Principle of least privilege: each tool should have the minimum permissions needed. A "file read" tool shouldn't be able to write. A "database query" tool should be read-only unless write access is explicitly needed for the task.
- Sandboxing: code execution should happen in a sandboxed environment (container, VM) with limited network access, filesystem access, and execution time. Never execute agent-generated code in the same process as the application.
- Confirmation for irreversible actions: before sending an email, making a purchase, deleting files, or pushing code, require human confirmation. The agent proposes the action, the human approves or rejects.
- Cost guardrails: set per-task budget limits (max tokens, max tool calls, max dollars). Alert and pause the agent when approaching limits. This prevents runaway loops from becoming expensive.
- Input validation: tool arguments from the LLM should be validated before execution. SQL injection via tool arguments is a real risk — parameterize queries, don't interpolate LLM-generated strings into SQL.
- Audit trail: log every tool call, every decision, every piece of context. This enables post-hoc analysis of agent behavior and is essential for debugging failures and security incidents.

## Textbook References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 11: Stream Processing (agent event loops as stream processors — consuming events, producing actions, maintaining state; the observe-think-act loop is a stateful stream processing topology)
  - Chapter 4: Encoding and Evolution (schema evolution principles apply to tool interfaces and MCP protocol design — how do you version agent tool APIs without breaking existing integrations?)

- **OSTEP** (Operating Systems: Three Easy Pieces) — Arpaci-Dusseau
  - Chapter 5: Process API (agents as processes — fork/exec model parallels multi-agent spawning; process isolation parallels agent sandboxing)
  - Chapters 13-16: Address Spaces and Memory (context window management is a memory management problem — working set, eviction policies, and the constraints of fixed-size address spaces all apply to finite context windows)

### Key Papers
- **"ReAct: Synergizing Reasoning and Acting in Language Models"** — Yao et al. (2023). The foundational paper on the reason-act-observe pattern for LLM agents.
- **"Toolformer: Language Models Can Teach Themselves to Use Tools"** — Schick et al. (Meta, 2023). Early work on LLMs learning to use tools autonomously.
- **"Voyager: An Open-Ended Embodied Agent with Large Language Models"** — Wang et al. (NVIDIA, 2023). LLM agent that explores and learns in Minecraft — demonstrates long-term memory and skill acquisition patterns.
- **"Generative Agents: Interactive Simulacra of Human Behavior"** — Park et al. (Stanford, 2023). Multi-agent simulation demonstrating memory architecture (retrieval, reflection, planning).
- **"LATS: Language Agent Tree Search"** — Zhou et al. (2023). Combines Monte Carlo Tree Search with LLM agents for more systematic exploration of action spaces.

### Recommended Blog Posts and Documentation
- **Anthropic** — "Building Effective Agents" (production agent architecture patterns, from simple to complex)
- **Anthropic** — "Model Context Protocol (MCP) Documentation" (protocol specification, architecture, implementation guides)
- **OpenAI** — "Function Calling Guide" (tool use implementation patterns)
- **LangChain Documentation** — "Agent Architectures" (framework-specific but illustrates the patterns well)
- **Simon Willison** — "Building and Evaluating AI Agents" (practical perspective on agent evaluation challenges)
- **Lilian Weng** — "LLM Powered Autonomous Agents" (comprehensive survey of agent architectures, memory systems, and planning approaches)

## Exercises

No implementation exercises for this subtopic. Agentic architecture is a rapidly evolving space where patterns are still being established — implementation exercises would become outdated quickly. Instead, this subtopic provides the conceptual framework for reasoning about agent design decisions.

**System design connection**: "Design an AI coding agent" and "Design a customer support agent system" are increasingly common system design interview questions. They require understanding orchestration patterns (ReAct vs Planner-Executor), context window management, tool use infrastructure (MCP), evaluation strategies, and cost modeling — all covered in this subtopic. The deep-dive questions above serve as practice problems. See also the [[../../part_4_design_practice/08_high_level_design/10_real_time_voice_ai.md|Real-Time Voice AI]] design exercise, which applies these agent architecture patterns to a latency-sensitive production system.
