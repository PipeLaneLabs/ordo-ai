# Agent workflow

How a coding agent, or a person, picks up, does and hands over a piece of work.

## 1. Start

1. Read [AGENTS.md](../../AGENTS.md), the [roadmap](../plan/roadmap.md) and the standards for the area you are changing. Then read the actual code and tests.
2. Check `git status`. If there is uncommitted work you did not make, ask before touching it.
3. Run the checks once to know the starting point.
4. Exercise the behaviour through its real entry point before you trust a document or a green test.

## 2. During

- Make the smallest change that meets the need, with its tests.
- Two agents never edit the same file at the same time.
- Record defects outside the task in the roadmap; do not fix them in passing.
- Ask first before large downloads, paid services, deleting someone's files, or any commit, push or publication.

## 3. Finish

Meet the [definition of done](engineering-standards.md#6-definition-of-done), then report:

```markdown
- Summary:
- Behaviour changes:
- Commands run, with results:
- NOT RUN, and why:
- Remaining defects and assumptions:
```

## 4. Review checklist

- The scope matches the task, and commits are small and conventional.
- The [design self-review](design-principles.md#4-self-review-before-each-commit) passes.
- Tests would fail without the change.
- Removed or weakened tests are named, with the reason.
- No secret, generated report or local path was added.
- Claims in the documents are true today.
