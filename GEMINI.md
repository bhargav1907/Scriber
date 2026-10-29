# Antigravity & Gemini Agent Instructions for Scriber

Refer to [`AGENTS.md`](./AGENTS.md) for full architectural guidelines, navigation rules, and technical invariants.

## Core Directives
1. **Always inspect `REPO_MAP.md` first**: Do not use broad `grep` or file reads; `REPO_MAP.md` contains the full class, signature, and IPC map in ~1,600 tokens.
2. **Update Map on Signature Changes**: Run `npm run map` after adding or modifying functions, endpoints, or IPC bridges.
3. **Use LSP (`code-lsp`) for Precision**: Use `go_to_definition` and `find_references` instead of raw text regex.
4. **Local & Private**: Everything runs locally on Apple Silicon (MLX Metal GPU Whisper + Ollama).
5. **Keep `README.md` Synchronized**: Update `README.md` whenever significant architectural, security, performance, or UI improvements occur.
6. **Attentional Anchoring & Question-First**: Resolve the user's immediate question or visual artifact first before executing any secondary work. Never initiate unasked refactorings.
7. **Targeted Scope Slicing**: Files > 150 lines MUST use `StartLine`/`EndLine` around target functions found in `REPO_MAP.md`. No blind full-file dumps.
8. **Quiet Test Invariant**: Run tests in quiet mode (`-q`) targeting specific methods to prevent stdout context bloat.
9. **Active Working Context Ledger**: Consult [`ACTIVE_CONTEXT.md`](./ACTIVE_CONTEXT.md) for active task state, invariants, and recent decisions instead of crawling past conversational transcripts. Keep it updated after every prompt for seamless agent handoffs.
10. **Mandatory Superpower Skills & `find-skills`**: Adhere to `using-skills` for every task. For any complex task, invoke `find-skills` to find and apply the apt skill from the open ecosystem and discover across `~/.gemini/config/skills/`, read the complete `SKILL.md` before acting, announce usage, and strictly apply the discipline. Never restrict to an arbitrary subset or rely on memory.
