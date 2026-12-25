# Design principles

Which principles apply here, what each one means in this code, and how to check it.

## 1. Principles that apply

| Principle | Rule here | Example |
|---|---|---|
| Single responsibility | You can name the purpose without "and" | `Workspace` confines files and tools; agents only prompt and parse |
| Open/closed | Extend by adding an entry, not by editing dispatch code | `PIPELINE` in `nodes.py`; `_CLIENTS` in `llm/factory.py` |
| Liskov substitution | A fake honours the real contract, including its errors | `ScriptedLLM` and `GoogleClient` both implement `BaseLLMClient` |
| Interface segregation | Depend on the smallest protocol that works | The graph needs only `Agent.execute` |
| Dependency inversion | Orchestration depends on protocols; `factory.py` picks concrete classes | `OrchestrationController(settings, agents)` |
| Separation of concerns | Deciding is apart from doing I/O | Gates are pure functions of an agent's result |
| KISS and YAGNI | The simplest design for today's need; no unused options | One dataclass describes a stage |
| DRY, rule of three | Extract at the third copy | Agents inherit `BaseAgent.__init__` |
| Encapsulation | No access to another class's private members | The API calls `WorkflowService`, not the graph |
| Fail fast, fail closed | Bad input raises; an unclear verdict rejects | `read_verdict` |
| Determinism where it matters | Tools and exit codes decide gates; the model advises | `StaticAnalysisAgent._failed_tools` |
| Bounded work | Every loop, retry, subprocess and budget has a limit | `max_iterations`, `TOOL_TIMEOUT_SECONDS`, `BudgetGuard` |

## 2. Principles that do not apply

| Principle | Why not |
|---|---|
| Microservices, event bus | One process runs a workflow; more parts add failure modes without benefit |
| Plugin framework for agents | The set of agents is fixed and known at build time |
| Generic workflow language | LangGraph already is one |

## 3. When principles conflict

The first that decides the question wins:

1. Security and secrets
2. Correctness, with no fake success
3. Simplicity
4. Clarity, over DRY
5. Performance, only when measured

## 4. Self-review before each commit

- [ ] Can I name each new unit's purpose without "and"?
- [ ] Does every gate reject when its input is missing?
- [ ] Is every new option used by a caller or a test?
- [ ] Does model output reach the disk or a process only through `Workspace`?
- [ ] Are failures logged with the workflow ID and re-raised or recorded?
- [ ] Do the tests go through the real entry point?
- [ ] Do the documents still match?
