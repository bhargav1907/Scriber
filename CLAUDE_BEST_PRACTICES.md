# 🤖 Claude Code & Autonomous Agent Master Blueprint (`CLAUDE.md` / `AGENTS.md`)

> **How to use this guide**: Copy the sections below into your new project.
> - Place **Part 1** in `CLAUDE.md` (or `AGENTS.md`) at your repository root.
> - Place **Part 2** in `ACTIVE_CONTEXT.md` as your living active memory ledger.
> - Place **Part 3** in `scripts/generate_repo_map.py` to automate token-efficient macro navigation.
> - Reference **Part 4 & 5** for advanced architectural design patterns and the complete 31-skill catalog.

---

## Part 1: Drop-in `CLAUDE.md` / `AGENTS.md` Template

```markdown
# 🤖 AI Agent Guidelines & Operating Invariants

This repository is optimized for autonomous AI coding agents (Claude Code, Cursor, Antigravity, Windsurf, etc.).
Follow these mandatory guidelines to maximize speed, eliminate scope creep, and minimize token waste.

---

## 🗺️ 1. Macro Navigation: Use `REPO_MAP.md` First

**Do NOT blindly crawl, search, or dump files.**
- An auto-generated, token-compact architectural map of all classes, methods, signatures, routes, and endpoints is maintained in `REPO_MAP.md`.
- **First Step**: Always inspect `REPO_MAP.md` first to locate exact files, function signatures, and structural relationships in **~1,500 tokens** instead of ingesting full source trees.
- **Maintenance**: Whenever you add, rename, or delete functions, classes, or endpoints, run:
  ```bash
  python3 scripts/generate_repo_map.py
  # or: npm run map
  ```

---

## 🔬 2. Micro Navigation: Precision Over Raw Text Search

- If Language Server Protocol (LSP) tools are available (`code-lsp` / `agent-lsp`):
  - Use `go_to_definition` and `find_references` for precise symbol resolution.
  - Use `inspect_symbol` for exact type signatures and docstrings.
  - Use compiler/linter diagnostics in memory before finalizing edits.
- Avoid loose full-repository regex grep searches when exact symbol references can be resolved directly.

---

## 🛑 3. Attentional Anchoring & Anti-Scope-Creep Protocol

To prevent context bloat, goal drift, and accidental multi-minute detours:

1. **Immediate Question-First Anchor**:
   - When the user asks a specific question or points out a bug, solve and answer THAT specific item FIRST.
   - NEVER initiate unasked background refactorings, test-suite rewrites, or architectural overhauls when answering a targeted question.
2. **Visual Artifact Priority**:
   - If an image, screenshot, or UI diagram is provided, the very first action MUST be inspecting and directly addressing that visual artifact.
3. **Proportional Effort (YAGNI)**:
   - A single-point fix or small change must take ≤ 1–2 tool calls.
   - Do NOT write new multi-file test suites, complex abstraction layers, or massive configuration scaffolding unless explicitly requested.
4. **Targeted Scope Slicing (No Blind Whole-File Dumps)**:
   - **Files ≤ 150 lines**: Full-file read is permitted for complete context.
   - **Files > 150 lines**: Look up line ranges in `REPO_MAP.md` or LSP first, and view ONLY the relevant function block ± 15 lines with `StartLine`/`EndLine` (or line offset ranges). Blind whole-file dumps on large files are strictly prohibited.
5. **Quiet Test Invariant**:
   - Run tests in quiet mode (`-q`) and target the specific test class or method under test rather than dumping hundreds of lines of stdout into the prompt context window.

---

## 🧠 4. Active Working Context Protocol (`ACTIVE_CONTEXT.md`)

To eliminate conversational token bloat and enable seamless cross-session handoffs between different agents:

1. **Single Source of Active State**:
   - `ACTIVE_CONTEXT.md` maintains the current focus, active goal, hardened technical invariants, and task checklist in ~400 tokens (< 100 lines).
   - Any agent starting a new turn or picking up the session cold must read `ACTIVE_CONTEXT.md` first to instantly understand the system state without needing prior conversational transcripts.
2. **Handoff & Maintenance Obligation**:
   - After every completed prompt or task step, update `ACTIVE_CONTEXT.md`:
     - Update **"Current Focus & Active Task"** with the exact status and clear next step.
     - Append newly discovered technical invariants, bug root causes, or architectural decisions under **"Architecture Decisions & Recent Invariants"**.
     - Check off completed items in **"Task Checklist"**.
   - Keep the file bounded (< 100 lines) by archiving or pruning legacy completed tasks.

---

## ⚡ 5. Mandatory Superpower Skills Protocol

To ensure consistent high-rigor engineering and eliminate guesswork, follow the **`using-skills`** core philosophy: **never restrict to an arbitrary subset of skills** and **never rely on vague memory**.

### Core Execution Rules
1. **Mandatory Discovery (`find-skills`)**:
   - Before attempting complex or unfamiliar tasks, check available skills (`~/.claude/skills/`, `~/.gemini/config/skills/`, or via `npx skills find <keyword>`).
2. **Read Full `SKILL.md` Before Announcing**:
   - Read the entire skill file before executing. Never assume memory or frontmatter summaries are sufficient.
3. **Announce Skill Usage**:
   - State explicitly: *"I've read the [Skill Name] skill and I'm using it to [specific objective]."*
4. **Follow Rules Rigorously**:
   - `systematic-debugging`: Enforce the **Iron Law**: `NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST` (Investigate → Hypothesize → Experiment → Fix). Never jump to speculative patches.
   - `test-driven-development`: Write failing test first (RED), write minimal implementation (GREEN), clean up (REFACTOR).
   - `condition-based-waiting`: Replace arbitrary `sleep()` timeouts with condition polling in asynchronous operations and tests.
   - `defense-in-depth`: Validate data at every boundary layer (API, backend, IPC, UI).
   - `verification-before-completion`: Run test suites or live verification commands and inspect actual outputs before claiming completion.

---

## 🛡️ 6. Hardened System Architecture Patterns (From Scriber)

1. **Deterministic Fast Path Before LLM (Zero-Token Offloading)**:
   - For deterministic transformations (e.g. stripping filler words, phonetic normalization, sanitizing inputs), use high-speed regex (<0.05ms) BEFORE or instead of calling an LLM.
   - Saves thousands of tokens, eliminates hallucination risks, reduces latency by 99%, and works offline.
2. **Multi-Layer Defense-in-Depth for Low-Level/OS Noise**:
   - When external C libraries, OS taps, or third-party drivers emit stderr noise or errors, handle them across all 3 layers:
     - **Layer 1 (OS/C level)**: Unix file descriptor redirection (`os.dup2` on fd 1/2) during native C calls.
     - **Layer 2 (Backend process)**: Catch-all exception handling and event-loop wrappers.
     - **Layer 3 (Host/IPC/UI)**: Stream-level filtering on subprocess stdout/stderr pipes.
3. **Zero Disk Round-Trip / In-Memory Streaming**:
   - Keep heavy payloads (audio frames, binary buffers, image arrays, tensors) strictly in RAM (e.g. float32 numpy arrays) between capture, preprocessing, and ML inference.
   - Eliminates disk I/O bottlenecks, SSD write wear, and temporary file race conditions.
4. **Resource Pre-Warming & Warm Standby Pattern**:
   - Do not tear down expensive resources (ML weights, audio streams, WebSocket connections) immediately upon idle.
   - Use a sliding idle timer (e.g. 25s warm standby): subsequent invocations reuse the warm resource with 0.0ms delay instead of incurring cold-start initialization latency.
5. **Atomic Guardrails & Concurrency Tokens**:
   - Protect delayed background tasks (clipboard restoration, idle resets, cleanup jobs) with atomic tokens:
     - Check change counters (e.g. `changeCount()`) before restoring state so you don't overwrite fresh user actions.
     - Use a monotonically increasing `ui_sequence` counter to invalidate stale async timeouts from previous sessions.
6. **Hardware-Level Event Injection (`kCGHIDEventTap`)**:
   - When simulating user input (keystrokes, shortcuts), inject events at the hardware input layer (`kCGHIDEventTap`) with `kCGEventSourceStateHIDSystemState`.
   - Avoid annotated session taps that are silently dropped by Chromium/Electron web views or sandboxed apps.
7. **Non-Disruptive Focus Preservation**:
   - Never steal or force window focus with `activateWithOptions_` if the user is already active in an external target application. Only restore focus if the agent/tool's own window stole the foreground.
8. **Visual Artifact Prototyping**:
   - Before presenting UI changes to the user, render them and take headless screenshots to verify layout, colors, and responsive metrics. Never guess visual presentation.
9. **Self-Healing Native OS Listeners**:
   - OS event taps can be disabled by the window server on system sleep/wake (`kCGEventTapDisabledByTimeout`). Event taps must monitor for disable flags and automatically re-enable themselves.

---

## 📝 7. Development Conventions

- **100% Local & Private**: No cloud telemetry, no analytics, no external tracking unless explicitly requested.
- **Git Commits**: Clean, atomic changes using conventional commit prefixes (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`).
- **Keep Documentation Synchronized**: When features, options, or architecture change, immediately update `README.md` and regenerate `REPO_MAP.md`.
```

---

## Part 2: Drop-in `ACTIVE_CONTEXT.md` Starter Template

Create `ACTIVE_CONTEXT.md` in the root of your project:

```markdown
# 🧠 Active Working Context & Memory Ledger (`ACTIVE_CONTEXT.md`)

> **Agent Directive**: This document is the single source of truth for the active task state, recent decisions, and technical invariants. 
> Read this file (~400 tokens) instead of re-reading or crawling extensive past conversation transcripts.

---

## 📌 Current Focus & Active Task
- **Current System Status**: [Describe current state, e.g. Core features running, tests passing]
- **Recent Resolutions**:
  - [Recent fix or feature completed]
- **Next Step**: [The exact next actionable item]

---

## 🛠️ Architecture Decisions & Recent Invariants (Hardened)
1. **[Invariant 1 Name]**: [Core technical constraint or architectural rule that must never be broken]
2. **[Invariant 2 Name]**: [Root cause discovery or protocol requirement]

---

## 📋 Task Checklist
- [x] [Completed task 1]
- [x] [Completed task 2]
- [ ] [Pending active task]
- [ ] [Future backlog task]
```

---

## Part 3: Generic `scripts/generate_repo_map.py` Generator

Place this lightweight Python script in `scripts/generate_repo_map.py`. It parses Python AST and JS/TS code without needing any third-party dependencies:

```python
#!/usr/bin/env python3
"""
Lightweight Architectural Repo Map Generator
Extracts classes, function signatures, docstrings, routes, and exports
into a compact token-efficient markdown file (~1,500 tokens).
"""

import os
import ast
import re
from pathlib import Path

def generate_repo_map(repo_root: Path) -> str:
    lines = [
        "# 🗺️ Codebase Architecture Map",
        "> Auto-generated AST & structural symbol map for token-efficient agent navigation.",
        "> Run `python3 scripts/generate_repo_map.py` to keep synchronized.",
        "",
    ]

    # 1. Python source files
    py_files = sorted(repo_root.glob("**/*.py"))
    py_targets = [
        f for f in py_files 
        if not any(part in f.parts for part in ["venv", ".venv", "__pycache__", "build", "dist", "tests"])
    ]
    if py_targets:
        lines.append("## 🐍 Python Modules")
        for f in py_targets:
            rel = f.relative_to(repo_root)
            try:
                tree = ast.parse(f.read_text(encoding="utf-8"))
                lines.append(f"\n### `{rel}`")
                doc = ast.get_docstring(tree)
                if doc:
                    lines.append(f"  > {doc.strip().splitlines()[0]}")
                for node in tree.body:
                    if isinstance(node, ast.ClassDef):
                        bases = [b.id for b in node.bases if isinstance(b, ast.Name)]
                        base_str = f"({', '.join(bases)})" if bases else ""
                        lines.append(f"  - **class `{node.name}{base_str}`**")
                        for item in node.body:
                            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                                if not item.name.startswith("__") or item.name == "__init__":
                                    args = [a.arg for a in item.args.args if a.arg != "self"]
                                    lines.append(f"    - `def {item.name}({', '.join(args)})`")
                    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        args = [a.arg for a in node.args.args]
                        prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
                        lines.append(f"  - `{prefix}def {node.name}({', '.join(args)})`")
            except Exception:
                pass

    # 2. JavaScript / TypeScript source files
    js_files = sorted(list(repo_root.glob("**/*.js")) + list(repo_root.glob("**/*.ts")))
    js_targets = [
        f for f in js_files 
        if not any(part in f.parts for part in ["node_modules", "dist", "build", ".next", "coverage"])
    ]
    if js_targets:
        lines.append("\n## 🌐 JavaScript & TypeScript")
        for f in js_targets:
            rel = f.relative_to(repo_root)
            content = f.read_text(encoding="utf-8", errors="ignore")
            lines.append(f"\n### `{rel}`")
            # Extract top-level functions and exports
            fns = re.findall(r'(?:export\s+)?(?:async\s+)?function\s+([a-zA-Z0-9_$]+)\s*\(([^)]*)\)', content)
            classes = re.findall(r'(?:export\s+)?class\s+([a-zA-Z0-9_$]+)', content)
            const_fns = re.findall(r'(?:export\s+)?const\s+([a-zA-Z0-9_$]+)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*=>', content)
            
            for c in classes:
                lines.append(f"  - **class `{c}`**")
            for fn_name, fn_args in fns:
                clean_args = ", ".join(a.strip().split(":")[0].strip() for a in fn_args.split(",") if a.strip())
                lines.append(f"  - `function {fn_name}({clean_args})`")
            for c_name, c_args in const_fns:
                clean_args = ", ".join(a.strip().split(":")[0].strip() for a in c_args.split(",") if a.strip())
                lines.append(f"  - `const {c_name} = ({clean_args}) => ...`")

    return "\n".join(lines) + "\n"

if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    output_path = root / "REPO_MAP.md"
    content = generate_repo_map(root)
    output_path.write_text(content, encoding="utf-8")
    print(f"✓ Generated {output_path} ({len(content)} chars, ~{len(content)//4} tokens)")
```

---

## Part 4: Package & Makefile Automation

In your `package.json`:
```json
{
  "scripts": {
    "map": "python3 scripts/generate_repo_map.py"
  }
}
```

Or in a `Makefile`:
```makefile
map:
	python3 scripts/generate_repo_map.py
```

---

## Part 5: Complete 31 Superpower Skills Catalog Reference

When working on any project, agents should select from the full battle-tested superpowers catalog:

### 🐞 Investigation & Diagnostics
- `systematic-debugging`: Four-phase debugging framework (Investigate → Hypothesize → Experiment → Fix). Never jump to solutions.
- `root-cause-tracing`: Trace bugs backward through call stack to find original trigger.
- `when-stuck`: Systematic triage and pivots when encountering dead ends or conflicting evidence.

### 🛡️ Architecture, Hardening & Robustness
- `defense-in-depth`: Validate at every layer data passes through to make bugs impossible.
- `simplification-cascades`: Identify the core insight that eliminates multiple components or complex state machines.
- `inversion-exercise`: Invert assumptions (*"what if the opposite were true?"*) to uncover hidden constraints.
- `collision-zone-thinking`: Force unrelated concepts together to discover emergent architectural properties.
- `scale-game`: Stress-test architectures at extremes (1000x load, instantaneous vs year-long durations).
- `meta-pattern-recognition`: Detect structural patterns spanning across 3+ distinct domains.
- `preserving-productive-tensions`: Retain competing valid approaches rather than forcing premature, sub-optimal compromises.
- `tracing-knowledge-lineages`: Trace historical evolution of design decisions to avoid repeating past architectural dead ends.

### 🧪 Testing & Reliability
- `test-driven-development`: Write failing test first (RED), write minimal implementation (GREEN), clean up (REFACTOR).
- `testing-anti-patterns`: Never test mock behavior. Never add test-only methods to production classes. Understand dependencies before mocking.
- `condition-based-waiting`: Replace arbitrary timeouts and `sleep()` calls with condition polling for reliable async operations.
- `verification-before-completion`: Run test suites or live verification commands and inspect actual outputs before claiming completion.

### 💡 Design, Ideation & Requirements
- `brainstorming`: Interactive Socratic design refinement to flesh out fully formed technical specs before writing code.
- `using-skills`: The foundational skill defining discovery, announcement, and mandatory execution rules.

### 📋 Planning, Execution & Delegation
- `writing-plans`: Create deterministic implementation plans with bite-sized tasks for zero-context execution.
- `executing-plans`: Execute plans in structured batches with review checkpoints.
- `subagent-driven-development`: Dispatch fresh subagents for isolated tasks with code review in between.
- `dispatching-parallel-agents`: Investigate and resolve independent problems concurrently.

### 🔍 Review, Git & Branch Management
- `requesting-code-review`: Dispatch code-reviewer subagent against plan requirements before proceeding.
- `receiving-code-review`: Process review feedback with technical rigor, not performative compliance or blind reverts.
- `using-git-worktrees`: Create isolated git worktrees with smart directory selection for safe parallel development.
- `finishing-a-development-branch`: Complete feature branches with structured merge, PR, or cleanup choices.

### 📚 Meta, Memory & Evolution
- `remembering-conversations`: Search past conversations for decisions, context, and established patterns.
- `writing-skills`: Author new skills using subagent test-driven development.
- `testing-skills-with-subagents`: RED-GREEN-REFACTOR for documentation and process skills.
- `sharing-skills`: Contribute skills back upstream via branch and PR.
- `pulling-updates-from-skills-repository`: Sync local skills with upstream repository updates.
- `gardening-skills-wiki`: Maintain links, naming, cross-references, and coverage across the skill registry.
