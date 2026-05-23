# Session 6 Study Guide: Agentic Architecture

> Build this iteratively. Read one section, understand it, then build that piece before moving on.

---

## Table of Contents
1. [The Problem — Why This Architecture?](#1-the-problem--why-this-architecture)
2. [The Big Picture — 4 Roles](#2-the-big-picture--4-roles)
3. [Schemas — The Contracts (schemas.py)](#3-schemas--the-contracts-schemaspy)
4. [Memory — The Brain's Long-Term Storage](#4-memory--the-brains-long-term-storage)
5. [Artifacts — Storing Large Content](#5-artifacts--storing-large-content)
6. [Perception — The Orchestrator](#6-perception--the-orchestrator)
7. [Decision — The Planner](#7-decision--the-planner)
8. [Action — The Executor](#8-action--the-executor)
9. [The Main Loop (agent6.py)](#9-the-main-loop-agent6py)
10. [Gateway V3 — LLM Routing](#10-gateway-v3--llm-routing)
11. [The 4 Test Queries Explained](#11-the-4-test-queries-explained)
12. [Assignment Checklist](#12-assignment-checklist)

---

## 1. The Problem — Why This Architecture?

### What You Had Before (Session 5)
One big agent that does everything:
```
User Query → [One Giant Prompt] → Answer
```

**Problems with this:**
- Hard to debug (which part went wrong?)
- Can't reuse parts independently
- No memory between runs — forgets everything
- Large payloads bloat every LLM call
- Can't optimize cost (uses big/expensive model even for trivial steps)

### What Session 6 Gives You
Decompose into 4 specialized roles, each with **one job** and **typed inputs/outputs**:

```
User Query
    │
    ▼
Memory (recall past facts)
    │
    ▼
Perception (what needs doing?)
    │
    ▼
Decision (how to do the next thing?)
    │
    ▼
Action (actually do it — no LLM!)
    │
    ▼
Memory (save what happened)
    │
    └──── repeat until done ────┐
```

**The key insight:**
> "A loop becomes an architecture when each role has a typed input, a typed output, and one job."

---

## 2. The Big Picture — 4 Roles

| Role | Job | Uses LLM? | Called when? |
|------|-----|-----------|--------------|
| **Memory** | Store & retrieve facts across runs | Only on write | Every iteration (read) + after every action (write) |
| **Perception** | Look at everything, decide what goals remain | Yes (Gemini) | Every iteration |
| **Decision** | Given one goal, pick the next action | Yes (routed) | Every iteration (once goal is known) |
| **Action** | Execute the chosen tool | No | Only when Decision picks a tool |

---

## 3. Schemas — The Contracts (schemas.py)

**Build this first.** Every role communicates only through these typed models. No raw dicts. No regex parsing LLM output.

### Why Pydantic?
- Forces you to be explicit about what each role produces
- Validation happens automatically — if Perception returns garbage, it fails loudly
- Makes each role independently testable

### The Models

```python
from pydantic import BaseModel
from typing import Literal
from datetime import datetime

# ── Memory ──────────────────────────────────────────────────────────────────

class MemoryItem(BaseModel):
    id: str
    kind: Literal["fact", "preference", "tool_outcome", "scratchpad"]
    keywords: list[str]           # used for keyword-match search (no LLM cost)
    descriptor: str               # one human-readable line describing the item
    value: dict                   # structured payload (what was remembered)
    artifact_id: str | None       # handle to artifact store, e.g. "art:09ff0a67"
    source: str                   # "user_query", "web_fetch", etc.
    run_id: str                   # which run created this
    goal_id: str | None           # which goal triggered this (if any)
    confidence: float
    created_at: datetime

# ── Artifacts ────────────────────────────────────────────────────────────────

class Artifact(BaseModel):
    id: str                       # "art:<sha256-prefix>"
    content_type: str             # "text/html", "application/json", etc.
    size_bytes: int
    source: str                   # URL or file path
    descriptor: str               # one line description

# ── Goals ────────────────────────────────────────────────────────────────────

class Goal(BaseModel):
    text: str                     # short imperative: "Fetch the Wikipedia page"
    done: bool                    # once True, stays True forever
    attach_artifact_id: str | None  # Perception sets this if Decision needs bytes

class Observation(BaseModel):
    goals: list[Goal]             # Perception's output — the full goal list

# ── Decision ─────────────────────────────────────────────────────────────────

class ToolCall(BaseModel):
    name: str                     # tool name, e.g. "fetch_url"
    arguments: dict               # tool arguments

class DecisionOutput(BaseModel):
    answer: str | None            # set if this iteration produces a final answer
    tool_call: ToolCall | None    # set if this iteration needs a tool
    # IMPORTANT: exactly one of these is populated, never both, never neither
```

### The Four Kinds of Memory Items

| Kind | What it stores | Example |
|------|---------------|---------|
| `fact` | Observed truths extracted from user or web | `"Claude Shannon was born April 30, 1916"` |
| `preference` | User-stated preferences | `"User prefers morning meetings"` |
| `tool_outcome` | Records of past tool calls | `"web_search for 'Tokyo activities' returned 3 results"` |
| `scratchpad` | Run-scoped working notes | Intermediate reasoning, temp values |

---

## 4. Memory — The Brain's Long-Term Storage

**File: `memory.py`**

### Why Memory?
Without it, every run starts from scratch. The agent can't remember that mom's birthday is May 15, or that it already fetched the Shannon Wikipedia page.

### Three Read Methods (no LLM cost)

```python
# 1. Keyword overlap — cheap, used in main loop every iteration
def read(query: str, history: list[dict]) -> list[MemoryItem]:
    # Splits query into keywords, returns items whose keywords overlap
    # No LLM. Pure string matching.
    ...

# 2. Structured filter — by kind, goal_id, or recency
def filter(kinds: list[str] | None, goal_id: str | None, recent: int | None) -> list[MemoryItem]:
    ...

# 3. LLM-scored relevance — only when you need semantic matching
def relevant(query: str) -> list[MemoryItem]:
    # One LLM call via Gateway. Expensive. Use sparingly.
    ...
```

### Two Write Methods

```python
# 1. Classify and store a raw text (e.g. user's query)
# Costs ONE LLM call to classify what kind of thing this is
def remember(raw_text: str, source: str, run_id: str, goal_id: str | None = None) -> MemoryItem:
    # LLM extracts: kind, keywords, descriptor, structured value
    ...

# 2. Record a tool call outcome — NO LLM cost (kind is always "tool_outcome")
def record_outcome(
    tool_call: ToolCall,
    result_text: str,
    artifact_id: str | None,
    run_id: str,
    goal_id: str,
) -> None:
    ...
```

### Persistence

```python
# All items live in state/memory.json
# Load on first read, write back after every mutation
# This is what makes memory survive across runs (Query C!)

MEMORY_PATH = Path("state/memory.json")

def _load() -> list[MemoryItem]: ...
def _save(items: list[MemoryItem]) -> None: ...
```

### Build Memory Step-by-Step
1. Create `state/` directory
2. Implement `_load()` and `_save()` with JSON serialization
3. Implement `read()` with simple keyword overlap
4. Implement `record_outcome()` — hardcoded `kind="tool_outcome"`, no LLM
5. Implement `remember()` — one LLM call to Gateway to classify
6. Test: write a fact, kill the program, restart, read it back

---

## 5. Artifacts — Storing Large Content

**Part of `memory.py` or its own `artifacts.py`**

### Why Artifacts?
Web pages can be 200KB+. If you put that in every LLM prompt, you'll blow the context window and spend a fortune. Instead:
- Store large blobs in files
- Memory stores only the **handle** (`"art:09ff0a67"`)
- Decision sees the bytes **only when Perception explicitly attaches them**

### The Rule
```
payload > 4KB  →  store to ArtifactStore, return handle
payload ≤ 4KB  →  return as plain text
```

### ArtifactStore API

```python
ARTIFACT_THRESHOLD = 4096  # 4KB

class ArtifactStore:
    def put(self, blob: bytes, *, content_type: str, source: str, descriptor: str) -> str:
        # sha256 of content → deduplicate identical fetches
        # Save to state/artifacts/<id>.bin and state/artifacts/<id>.json
        # Return "art:<sha256-prefix>"
        ...

    def get_bytes(self, artifact_id: str) -> bytes:
        # Read state/artifacts/<id>.bin
        ...

    def get_meta(self, artifact_id: str) -> Artifact:
        # Read state/artifacts/<id>.json
        ...

    def exists(self, artifact_id: str) -> bool:
        ...
```

### File Layout
```
state/
├── memory.json
└── artifacts/
    ├── art_09ff0a67.bin    ← raw bytes (the HTML page)
    └── art_09ff0a67.json   ← metadata (Artifact model)
```

### How Artifacts Flow Through the System
```
Action fetches URL
    → response > 4KB
    → ArtifactStore.put(bytes) → "art:09ff0a67"
    → record_outcome(..., artifact_id="art:09ff0a67")
    
Memory stores: MemoryItem(kind="tool_outcome", artifact_id="art:09ff0a67", ...)

Perception sees in memory hits: "art:09ff0a67 exists, fetch_url succeeded"
    → Sets Goal(attach_artifact_id="art:09ff0a67") on the next goal

Main loop: goal.attach_artifact_id is set
    → ArtifactStore.get_bytes("art:09ff0a67") → 200KB bytes
    → Pass to Decision as "ATTACHED ARTIFACTS:"

Decision reads bytes from the prompt → extracts the info → returns answer
```

---

## 6. Perception — The Orchestrator

**File: `perception.py`**

### Why Perception?
Without it, the agent has no concept of "what still needs to be done." It would redo completed work, forget intermediate results, and have no way to decide if the query is fully answered.

### What Perception Does
Every iteration, Perception:
1. Reads the query, memory hits, history, and previous goals
2. Decides which goals are done (based on history)
3. Decides if an artifact should be attached to the next goal
4. Returns the updated goal list

### The 4 Rules Perception Must Follow

```
Rule 1: If prior_goals is empty → decompose query into bounded goals
        Each goal is a short imperative statement
        e.g. "Fetch the Wikipedia page for Claude Shannon"

Rule 2: For each prior goal → mark done: true if history shows it's satisfied
        Once done = True, it NEVER goes back to False

Rule 3: For the first unfinished goal → decide if it needs artifact bytes
        If yes → set goal.attach_artifact_id to a handle from memory hits

Rule 4: Preserve goal order — never reorder, insert in middle, or drop goals
```

### Function Signature

```python
def observe(
    query: str,
    hits: list[MemoryItem],
    history: list[dict],
    prior_goals: list[Goal],
    run_id: str,
) -> Observation:
    # One LLM call via Gateway (auto_route="perception", provider="g" for Gemini)
    # temperature=1.0 (Gemini loops at temperature=0 with structured output)
    ...
```

### System Prompt Structure (what you send to the LLM)

```
You are the Perception module of an agent system.
Your job: maintain a typed goal list across iterations.

FOUR OBLIGATIONS:
1. If PRIOR GOALS is empty: decompose the query into bounded goals.
2. Mark each goal done=true the moment HISTORY satisfies it.
   Once done, stays done.
3. For the first unfinished goal: decide if it needs artifact bytes.
   If yes: set attach_artifact_id to one of the handles in MEMORY HITS.
4. Preserve goal order. Never reorder, insert mid-list, or drop a goal.

--- QUERY ---
{query}

--- MEMORY HITS ---
{formatted_memory_hits}

--- HISTORY ---
{formatted_history}

--- PRIOR GOALS ---
{formatted_prior_goals}

Respond with valid JSON matching the Observation schema.
```

### Safety Nets in Perception
- **Indexed artifact references**: Present memory items with integer index `i`. Perception emits an integer (not the `art:` string). Loop maps int → actual handle. Prevents hallucinated handles.
- **Synthesis trigger**: If the goal contains words like "synthesize", "extract", "compare" and an artifact exists in hits → auto-attach most recent artifact.
- **Sticky-done**: Once `done=True`, your code enforces it — don't let Perception un-done a completed goal.

---

## 7. Decision — The Planner

**File: `decision.py`**

### Why Decision?
Perception knows *what* needs doing. Decision knows *how* to do the next step. By separating them, Decision gets a clean, focused context: just one goal, the relevant memory hits, and the attached artifact bytes.

### What Decision Does
Given exactly one goal, returns exactly one of:
- A **ToolCall** (use `web_search`, `fetch_url`, etc.)
- An **Answer** (the final text for this goal)

Never both. Never neither.

### Function Signature

```python
def next_step(
    goal: Goal,
    hits: list[MemoryItem],
    attached: list[tuple[str, bytes]],  # (artifact_id, raw_bytes)
    history: list[dict],
    mcp_tools: list[dict],              # tool schemas from MCP server
) -> DecisionOutput:
    # Routed via auto_route="decision"
    # Router picks TINY for simple goals, LARGE for complex ones
    ...
```

### The 3 Rules in Decision's System Prompt

```
Rule 1 (Binary choice):
    Respond with EXACTLY ONE of:
    - {"answer": "<text>", "tool_call": null}
    - {"answer": null, "tool_call": {"name": "...", "arguments": {...}}}
    Never both. Never neither.

Rule 2 (Artifact handles):
    Strings starting with "art:" are internal handles — NOT file paths or URLs.
    MCP tools reject "art:" prefixes.
    If you need artifact bytes, they appear under ATTACHED ARTIFACTS:.
    Read them from there. Never pass "art:..." to a tool.

Rule 3 (Substantive answers):
    When goal asks for extraction, list, comparison, or selection:
    Answer must be ≥ 3 sentences OR a list of items.
    Do NOT return meta-answers like "the page has been fetched, what would you like?"
```

### System Prompt Structure

```
You are the Decision module. Given one goal, produce one action.

AVAILABLE TOOLS:
{json.dumps(mcp_tools, indent=2)}

--- GOAL ---
{goal.text}

--- MEMORY HITS ---
{formatted_hits}

--- HISTORY ---
{formatted_history}

--- ATTACHED ARTIFACTS ---
{formatted_attached}   ← raw bytes decoded as UTF-8 (or first 100KB)

Respond with valid JSON matching DecisionOutput schema.
```

---

## 8. Action — The Executor

**File: `action.py`**

### Why Action?
Keep LLM calls out of tool dispatch. Action is pure Python — it takes a `ToolCall` and runs it via MCP. No reasoning, no LLM calls, no decisions.

### What Action Does
1. Receives a `ToolCall` from Decision
2. Dispatches it to the MCP server
3. If result > 4KB → stores to ArtifactStore, returns handle
4. Returns `(descriptor, artifact_id_or_None)`

### Function Signature

```python
async def execute(
    session: ClientSession,   # active MCP session
    tool_call: ToolCall,
) -> tuple[str, str | None]:  # (short descriptor, artifact_id or None)
    ...
```

### Guard: Artifact Handle Check

```python
# Before dispatching: check if any argument is an artifact handle
for key, val in tool_call.arguments.items():
    if isinstance(val, str) and val.startswith("art:"):
        return f"ERROR: argument '{key}' is an artifact handle, not a valid path/URL", None
```

This catches cases where a small/cheap model passes an `art:` handle to `fetch_url` or `read_file`.

### Available MCP Tools

| Tool | What it does |
|------|-------------|
| `web_search` | Search the web, return result snippets |
| `fetch_url` | Fetch URL, return HTML/text content |
| `get_time` | Get current time |
| `currency_convert` | Convert between currencies |
| `read_file` | Read a local file |
| `list_dir` | List directory contents |
| `create_file` | Create a new file |
| `update_file` | Overwrite a file |
| `edit_file` | Edit part of a file |

---

## 9. The Main Loop (agent6.py)

**File: `agent6.py`**

This is the orchestrator that calls all 4 roles in sequence.

```python
import uuid
from pathlib import Path

MAX_ITERATIONS = 20

async def run(query: str) -> str:
    run_id = uuid.uuid4().hex[:8]
    history: list[dict] = []
    prior_goals: list[Goal] = []

    # Step 0: Classify the user's query into memory BEFORE the loop
    # Why? So facts/preferences in the query persist across runs (Query C!)
    memory.remember(query, source="user_query", run_id=run_id)

    async with mcp_session() as session:
        mcp_tools = await load_tools(session)

        for it in range(1, MAX_ITERATIONS + 1):

            # Step 1: Recall — what do we know?
            hits = memory.read(query, history)

            # Step 2: Perceive — what still needs doing?
            obs = perception.observe(query, hits, history, prior_goals, run_id)
            prior_goals = obs.goals

            # Check if everything is done
            if all(g.done for g in obs.goals):
                break

            # Step 3: Get the first unfinished goal
            goal = next(g for g in obs.goals if not g.done)

            # Step 4: Attach artifact bytes if Perception requested it
            attached = []
            if goal.attach_artifact_id and artifacts.exists(goal.attach_artifact_id):
                attached.append((
                    goal.attach_artifact_id,
                    artifacts.get_bytes(goal.attach_artifact_id),
                ))

            # Step 5: Decide — what's the next action?
            out = decision.next_step(goal, hits, attached, history, mcp_tools)

            # Step 6a: If it's an answer, record it and continue
            if out.answer:
                history.append({
                    "iter": it, "kind": "answer",
                    "goal_text": goal.text, "text": out.answer
                })
                continue

            # Step 6b: If it's a tool call, execute it
            descriptor, art_id = await action.execute(session, out.tool_call)

            # Step 7: Record the outcome in memory
            memory.record_outcome(
                tool_call=out.tool_call,
                result_text=descriptor,
                artifact_id=art_id,
                run_id=run_id,
                goal_id=goal.text,  # use goal text as ID (positional identity)
            )

            history.append({
                "iter": it, "kind": "action",
                "goal_text": goal.text,
                "tool": out.tool_call.name,
                "arguments": out.tool_call.arguments,
                "result_descriptor": descriptor[:300],
                "artifact_id": art_id,
            })

    return extract_final_answer(history)
```

### Extracting the Final Answer

```python
def extract_final_answer(history: list[dict]) -> str:
    # Return the last answer in history (most recent goal's answer)
    answers = [h["text"] for h in history if h["kind"] == "answer"]
    return answers[-1] if answers else "No answer produced."
```

---

## 10. Gateway V3 — LLM Routing

**This is provided by the course — you use it, not build it.**

### Why a Gateway?
- Different roles need different models (cheap vs. expensive)
- Provider overrides (force Gemini for Perception's reliability)
- Structured output validation (returns valid Pydantic JSON)

### How to Call It

```python
# For Perception — always uses Gemini
response = gateway.call(
    prompt=perception_prompt,
    response_format=Observation,  # Pydantic model → JSON Schema validation
    auto_route="perception",
    provider="g",                 # "g" = Gemini
    temperature=1.0,              # MUST be 1.0 — Gemini loops at 0
)

# For Memory classification — uses Gemini
response = gateway.call(
    prompt=classify_prompt,
    response_format=MemoryItem,
    auto_route="memory",
    provider="g",
)

# For Decision — router picks TINY or LARGE based on context size
response = gateway.call(
    prompt=decision_prompt,
    response_format=DecisionOutput,
    auto_route="decision",
)
```

### What auto_route Means
- `"perception"` → pinned to Gemini
- `"memory"` → pinned to Gemini  
- `"decision"` → router pool selects TINY (cheap) or LARGE (capable) model

### Gateway Honest Answers (Don't Panic)
These in logs are **not bugs** — they're provider limitations:
- `reasoning_applied: false` → model ignored reasoning parameter
- `cache_read_tokens: 0` → free tier doesn't support caching
- `fallback_used: true` → all router LLMs were overloaded, used deterministic rule

---

## 11. The 4 Test Queries Explained

### Query A — Artifact Attach Test
```
"Fetch https://en.wikipedia.org/wiki/Claude_Shannon and tell me his 
birth date, death date, and three key contributions."
```
**What it tests:** Can Perception detect that Decision needs raw artifact bytes?

**Expected flow (3 iterations):**
```
Iter 1: Decision → fetch_url(Wikipedia) → art:09ff0a67 stored
Iter 2: Perception attaches art:09ff0a67 → Decision reads bytes → ANSWER
Iter 3: Perception marks all goals done → exit
```

**What could go wrong:**
- Perception doesn't set `attach_artifact_id` → Decision tries to re-fetch
- Decision passes `art:09ff0a67` to `read_file` → Action guard rejects it
- Answer is too short (violates Rule 3) → loop goes extra iterations

---

### Query B — Multi-Goal + Memory Carryover
```
"Find 3 family-friendly things to do in Tokyo this weekend.
Check Saturday's weather forecast and tell me which one is most appropriate."
```
**What it tests:** Multiple goals; weather fact from iteration 2 must influence iteration 3.

**Expected flow (≤ 6 iterations):**
```
Iter 1: Goal 1 — web_search Tokyo activities → 3 results
Iter 2: Goal 2 — fetch_url weather → "patchy rain, 18C"
        Memory saves: fact "Tokyo Saturday weather: patchy rain, 18C"
Iter 3: Goal 3 — read memory hit with weather → ANSWER choosing indoor activity
```

**What could go wrong:**
- Memory doesn't save weather as a `fact` → Goal 3 Decision can't access it
- Perception marks Goal 2 done prematurely → Goal 3 makes wrong choice

---

### Query C — Durable Memory Across Runs
```
Run 1: "My mom's birthday is 15 May 2026. Remember that and give me 
        calendar reminders for two weeks before and on the day."

Run 2 (separate run): "When is mom's birthday?"
```
**What it tests:** `memory.remember(query)` in Step 0 persists across runs.

**Critical:** `memory.remember()` is called BEFORE the loop, on the raw query. That's how "My mom's birthday is 15 May 2026" gets classified as a `fact` and saved.

**Expected flow:**
- Run 1: remember query → loop creates 2 reminder files → exits
- Run 2: `memory.read("mom's birthday", [])` hits the fact from Run 1 → ANSWER

**What could go wrong:**
- `memory.json` not written to disk (only in-memory state)
- Keyword overlap doesn't match ("mom" ≠ "mother")
- `state/` directory deleted between runs

---

### Query D — Multi-Source Synthesis
```
"Search for 'Python asyncio best practices', read the top 3 results,
and give me a short numbered list of advice they agree on."
```
**What it tests:** 3 separate artifacts → Perception attaches one for synthesis → Decision synthesizes.

**Expected flow (5-7 iterations):**
```
Iter 1: web_search → 3 URLs
Iter 2: fetch_url result1 → art:abc1
Iter 3: fetch_url result2 → art:abc2
Iter 4: fetch_url result3 → art:abc3
Iter 5: Perception detects "synthesize" goal → attaches art:abc1 (or most recent)
        Decision reads attached bytes → ANSWER (numbered list of common advice)
```

**What could go wrong:**
- Perception doesn't attach artifact for synthesis goal → Decision answers from memory only (weak answer)
- Decision receives all 3 artifacts at once → context window overflow
- Answer is just "I've read 3 sources" → violates Rule 3

---

## 12. Assignment Checklist

### Files to Build
- [ ] `schemas.py` — all Pydantic models (build this first)
- [ ] `memory.py` — Memory + ArtifactStore
- [ ] `perception.py` — Perception role
- [ ] `decision.py` — Decision role
- [ ] `action.py` — Action role
- [ ] `agent6.py` — main loop + entry point

### Hard Requirements
- [ ] All 4 queries produce correct answers
- [ ] Iteration count ≤ 2× expected (A: ≤6, B: ≤12, C: ≤8/≤4, D: ≤14)
- [ ] Query C: Run 2 retrieves what Run 1 wrote (durable memory)
- [ ] No raw dicts between roles — only Pydantic models
- [ ] Every LLM call goes through Gateway V3 — no direct SDK calls
- [ ] `state/` directory gitignored, cleaned between fresh attempts

### Tech Constraints
- [ ] Python with `uv` for dependencies
- [ ] Pydantic v2
- [ ] MCP server via stdio transport
- [ ] No LangChain, LangGraph, CrewAI

### Deliverables
- [ ] GitHub repo with code + README
- [ ] README explains how to run each query
- [ ] Terminal output from clean state showing all 4 queries
- [ ] YouTube video demonstrating all 4 queries end-to-end

---

## Build Order (Recommended)

```
1. schemas.py          — the foundation, everything depends on this
2. memory.py (storage) — _load(), _save(), record_outcome() (no LLM yet)
3. artifacts.py        — put(), get_bytes(), exists()
4. memory.py (read)    — read() with keyword overlap
5. memory.py (write)   — remember() with one Gateway LLM call
6. action.py           — pure MCP dispatch, artifact threshold logic
7. decision.py         — one Gateway call, parse DecisionOutput
8. perception.py       — one Gateway call, parse Observation
9. agent6.py           — wire everything together
10. Test Query A        — simplest artifact flow
11. Test Query C        — durable memory (reveals persistence bugs early)
12. Test Query B        — multi-goal
13. Test Query D        — synthesis
```

---

## Quick Reference Card

```
Memory reads:  keyword overlap (free) | filter (free) | relevant (1 LLM call)
Memory writes: remember (1 LLM call)  | record_outcome (free)

Perception:  1 LLM call per iteration, Gemini, temperature=1.0
Decision:    1 LLM call per iteration, router picks model tier
Action:      0 LLM calls, pure MCP dispatch

Artifact threshold: 4KB
Artifact handles:   "art:<sha256-prefix>"
Artifact guard:     reject any tool arg starting with "art:"

Goal rules: positional identity, sticky-done, never reorder
Answer rule: ≥3 sentences OR a list — never a meta-answer
```
