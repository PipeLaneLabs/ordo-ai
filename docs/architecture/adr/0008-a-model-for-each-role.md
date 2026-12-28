# ADR-0008: A model for each role, from the providers whose key is set

**Status:** accepted, 2026-12-28

## Context

Every run used Google Gemini, with one model for most agents and a stronger one for those that write code or judge work. People have keys for other providers, and want to try other models for single roles.

## Decision

- The keys come from the settings, never from the browser. A codespace takes them from the person's Codespaces secrets. The app offers a provider only if its key is set, and one key is enough.
- `src/llm/catalog.py` is the one list of providers. A choice names both, such as `openai:gpt-6.2-sol`, because two providers can offer the same model.
- Most people see two menus. **Customize** shows every role under its tier. A role without a choice follows the two menus.
- The models of a run are saved with it, so it goes on with the same ones after a restart. If a key is gone, the run waits.
- The app says when a mix has no published results.

## Consequences

- Prices for Google and OpenAI are in the code, from their public price lists, because their replies do not include a cost. Someone must update them. OpenRouter publishes its list and reports the cost of each call.
- A chosen model runs without a fallback if it is not from the main provider.
- Only two Gemini mixes are measured. OpenAI was tested against a stand-in, not with a real key.
