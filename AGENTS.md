# 🤖 AI Agent Guidelines for Scriber (`AGENTS.md`)

This repository is optimized for autonomous AI coding agents (Claude Code, Cursor, Windsurf, ChatGPT, Hermes, Antigravity, Aider, etc.). 
Follow these guidelines to minimize token usage and maximize navigation speed and accuracy.

---

## 🗺️ 1. Macro Navigation: Use `REPO_MAP.md` First

**Do NOT blindly crawl or grep the codebase.**
- An auto-generated, token-compact architectural map of all classes, methods, signatures, IPC bridges, and WebSocket endpoints is maintained in [`REPO_MAP.md`](file:///Users/bhargavsinguluri/Documents/Scriber/REPO_MAP.md).
- **First Step**: Always inspect `REPO_MAP.md` to identify exact file locations, function names, and structural relationships in **~1,600 tokens** instead of ingesting full source files.
- **Maintenance**: Whenever you add, rename, or delete functions, routes, or IPC events, run:
  ```bash
  npm run map
  ```
  *(or `python3 scripts/generate_repo_map.py`)* to keep the architectural map synchronized.

---

## 🔬 2. Micro Navigation: Use LSP Over Text Search

If the environment has an active Language Server Protocol (LSP) tool or MCP server (`code-lsp` / `agent-lsp`):
- Use `go_to_definition` and `find_references` for precise symbol resolution instead of loose grep matches.
- Use `inspect_symbol` for type signatures and docstrings.
- Use compiler diagnostics to catch type or syntax errors in memory before finalizing edits.

---

## 🏗️ 3. Architecture & Data Flow

```
[ Microphone Audio ] 
        │
        ▼ (sounddevice PCM stream)
[ AudioRecorder (backend/audio_recorder.py) ]
        │
        ▼ (in-memory float32 numpy array — zero disk round-trip)
[ Transcriber (backend/transcriber.py) ] ──▶ Apple Silicon Metal GPU (mlx-whisper large-v3-turbo, ~0.6s)
        │
        ▼ (raw acoustic transcript)
[ LLMCleaner (backend/llm_cleaner.py) ] ──▶ Ollama /api/chat (persistent keep-alive connection reuse)
        │
        ▼ (polished text)
[ Clipboard (backend/clipboard.py) ] ────▶ Native AppKit & Quartz CGEventPost Cmd+V (<0.5ms) + restore
        │
        ▼ (WebSocket status & level events)
[ Electron Main (main.js) ] ──────────────▶ IPC bridge (preload.js) ──▶ Renderers (src/widget.js & src/renderer.js)
```

### Key Technical Invariants
1. **Physical `Fn` Key Swallowing & Auto-Recovery**:
   - Managed in [`backend/fn_listener.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/fn_listener.py) using a Quartz `kCGHIDEventTap` intercepting keycode 63.
   - Must swallow the event (`return None`) to prevent the macOS emoji picker popup.
   - Automatically recovers on sleep/wake timeouts via `kCGEventTapDisabledByTimeout` re-enabling.
2. **Context-Aware App Detection**:
   - Managed in [`backend/context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/context_detector.py) using in-process `NSWorkspace` (<1ms) and reverse-DNS **Bundle Identifiers** (`com.brave.Browser`, `com.google.antigravity-ide`, `com.microsoft.VSCode`, etc.).
   - Distinguishes Scriber's own Electron process from external Electron apps (like Antigravity IDE or VS Code).
3. **Silence Hallucination Guards**:
   - Managed in [`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py) with RMS acoustic energy gate (`rms < 0.003`) and silence phrase filter (`"Thank you."`, `"[Music]"`).
4. **Dynamic Audio Device Monitoring**:
   - Background watcher in [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py) polls CoreAudio every 5 seconds to switch default input on AirPods / Bluetooth connection.

---

## 🚀 4. Useful Commands

```bash
# Start Scriber (spawns Python FastAPI backend on :58932 + Electron HUD)
npm start

# Regenerate the architectural repo map (<50ms)
npm run map

# Test Python backend health
curl -s http://127.0.0.1:58932/api/health

# Run test or check venv packages
backend/venv/bin/python3 -c "import mlx_whisper; print('MLX ready')"
```

---

## 📝 5. Development Conventions
- **No telemetry, 100% local**: No cloud APIs, no analytics, no external tracking.
- **Git commits**: Always commit clean, descriptive atomic changes with conventional commit prefixes (`feat:`, `fix:`, `refactor:`, `docs:`).
- **Git push cadence**: Push verified commits to `origin/main` whenever a feature or bug fix is completed and confirmed (or after ~5–6 local commits) so GitHub stays in sync.
- **Keep `README.md` Synchronized**: Whenever a significant feature, optimization, architecture upgrade, or security change is introduced, inspect [`README.md`](./README.md) and update it to clearly showcase the new capability, metrics, shortcuts, and architecture.

---

## 🛑 6. Attentional Anchoring & Anti-Scope-Creep Protocol

To prevent context bloat, goal drift, and accidental multi-minute detours:

1. **Immediate Question-First Anchor**:
   - When the user asks a specific question, points out a bug, or provides a screenshot, solve and answer THAT specific item FIRST.
   - NEVER initiate unasked background refactorings, test-suite creations, or architectural overhauls when responding to a targeted question.
2. **Visual Artifact Priority**:
   - If an image or screenshot is provided, the very first action MUST be inspecting and directly addressing that visual artifact.
3. **Proportional Effort (YAGNI)**:
   - A single-point fix (e.g., removing an obsolete setting or updating a label) must take $\le$ 1–2 tool calls.
   - Do NOT write new multi-file test suites, documentation plans, or refactorings unless explicitly requested.
4. **Targeted Scope Slicing (No Blind Whole-File Dumps)**:
   - **Files $\le$ 150 lines**: Full-file `view_file` is permitted for complete context.
   - **Files > 150 lines**: Must look up line ranges in [`REPO_MAP.md`](file:///Users/bhargavsinguluri/Documents/Scriber/REPO_MAP.md) or LSP first, and view ONLY the relevant function block $\pm$ 15 lines with `StartLine`/`EndLine`. Calling `view_file` without line bounds on large files is strictly prohibited.
5. **Quiet Test Invariant**:
   - Run tests in quiet mode (`-q`) and target the specific test class/method under test (e.g. `python3 -m unittest -q tests.test_api_endpoints.TestApiEndpoints.test_config_endpoints`) rather than dumping hundreds of lines of stdout into the prompt.
---

## 🧠 7. Active Working Context Protocol (`ACTIVE_CONTEXT.md`)

To eliminate conversational token bloat and enable seamless cross-session handoffs between different agents:
1. **Single Source of Active State**:
   - [`ACTIVE_CONTEXT.md`](file:///Users/bhargavsinguluri/Documents/Scriber/ACTIVE_CONTEXT.md) maintains the current focus, active goal, hardened technical invariants, and task checklist in ~400 tokens.
   - Any agent starting a new turn or picking up the session cold must read `ACTIVE_CONTEXT.md` first to instantly understand the system state without needing prior conversation transcripts.
2. **Handoff & Maintenance Obligation**:
   - After every completed prompt or task step, update `ACTIVE_CONTEXT.md`:
     - Update **"Current Focus & Active Task"** with the exact current status and clear next step.
     - Append any newly hardened technical invariant or architectural decision under **"Architecture Decisions & Recent Invariants"**.
     - Check off completed items in **"Task Checklist"**.
   - Keep the file bounded (< 100 lines) by archiving or pruning legacy items.

---

## ⚡ 8. Mandatory Superpower Skills Protocol

To ensure consistent high-rigor engineering and eliminate guesswork, agents must follow the **`using-skills`** core philosophy: **never restrict to an arbitrary subset of skills** and **never rely on vague memory**.

### Core Execution Rules
1. **Mandatory Pre-Task Discovery & `find-skills`**: For any complex or specialized task, actively use the `find-skills` skill to discover and identify the apt, battle-tested skill across the agent ecosystem (`npx skills find` / leaderboard) in addition to inspecting the local skills catalog in `~/.gemini/config/skills/`.
2. **Read Full `SKILL.md` Before Announcing**: Use `view_file` to read the entire skill file before executing. Never assume memory or frontmatter summaries are sufficient.
3. **Announce Skill Usage**: State explicitly: *"I've read the [Skill Name] skill and I'm using it to [specific objective]."*
4. **Follow Rules Rigorously**: Many skills enforce strict invariants (e.g. Red-Green-Refactor, Investigate-Hypothesize-Experiment-Fix, condition-based polling instead of sleeps). Do not dilute the discipline.

### Complete Superpowers Catalog by Operational Phase
- **🐞 Investigation & Diagnostics**:
  - `systematic-debugging`: Four-phase debugging framework (Investigate → Hypothesize → Experiment → Fix). Never jump to solutions.
  - `root-cause-tracing`: Trace bugs backward through the call stack to the original trigger.
  - `when-stuck`: Systematic triage and pivots when encountering dead ends or conflicting evidence.
- **🛡️ Architecture, Hardening & Robustness**:
  - `defense-in-depth`: Validate and guard at every layer data passes through (backend, IPC, frontend, OS tap) to make failures impossible.
  - `simplification-cascades`: Identify the core insight that eliminates multiple components or complex state machines.
  - `inversion-exercise`: Invert assumptions (*"what if the opposite were true?"*) to uncover hidden constraints.
  - `collision-zone-thinking`: Force unrelated concepts together to discover emergent architectural properties.
  - `scale-game`: Stress-test architectures at extremes (1000x load, instantaneous vs year-long durations).
  - `meta-pattern-recognition`: Detect structural patterns spanning across 3+ distinct domains.
  - `preserving-productive-tensions`: Retain competing valid approaches rather than forcing premature, sub-optimal compromises.
  - `tracing-knowledge-lineages`: Trace historical evolution of design decisions to avoid repeating past architectural dead ends.
- **🧪 Testing & Reliability**:
  - `test-driven-development`: Write failing test first (RED), write minimal implementation (GREEN), clean up (REFACTOR).
  - `testing-anti-patterns`: Never test mock behavior. Never add test-only methods to production classes. Understand dependencies before mocking.
  - `condition-based-waiting`: Replace arbitrary timeouts and `sleep()` calls with condition polling for rock-solid async operations.
  - `verification-before-completion`: Run test suites or live verification commands and inspect actual outputs before claiming completion.
- **💡 Design, Ideation & Requirements**:
  - `brainstorming`: Interactive Socratic design refinement to flesh out fully formed technical specs before writing code.
  - `using-skills`: The foundational skill defining discovery, announcement, and mandatory execution rules.
- **📋 Planning, Execution & Delegation**:
  - `writing-plans`: Create deterministic implementation plans with bite-sized tasks for zero-context execution.
  - `executing-plans`: Execute plans in structured batches with review checkpoints.
  - `subagent-driven-development`: Dispatch fresh subagents for isolated tasks with code review in between.
  - `dispatching-parallel-agents`: Investigate and resolve independent problems concurrently.
- **🔍 Review, Git & Branch Management**:
  - `requesting-code-review`: Dispatch code-reviewer subagent against plan requirements before proceeding.
  - `receiving-code-review`: Process review feedback with technical rigor, not performative compliance or blind reverts.
  - `using-git-worktrees`: Create isolated git worktrees with smart directory selection for safe parallel development.
  - `finishing-a-development-branch`: Complete feature branches with structured merge, PR, or cleanup choices.
- **📚 Meta, Memory & Evolution**:
  - `remembering-conversations`: Search past conversations for decisions, context, and established patterns.
  - `writing-skills`: Author new skills using subagent test-driven development.
  - `testing-skills-with-subagents`: RED-GREEN-REFACTOR for documentation and process skills.
  - `sharing-skills`: Contribute skills back upstream via branch and PR.
  - `pulling-updates-from-skills-repository`: Sync local skills with upstream repository updates.
  - `gardening-skills-wiki`: Maintain links, naming, cross-references, and coverage across the skill registry.

