# Week05 LLM engineering acceptance (offline only)

## Implemented boundary

- `contracts.config.LLMProfile`: default OFF, only `openai`, `anthropic`, `google-genai`,
  credential **environment-variable name** (`env_key`; `envKey` accepted), explicit provider/model.
  Rejects inline key fields and URLs with user info, query strings or fragments.
- `llm.config.load_profiles(path)`: only `[profiles.NAME]` tables; no SDK/network/install.
  `profile_status(profile, environ=None)` returns ready/reasons/driver/provider/model/off/base_url,
  never the environment value.
- `LLMFacade(profile, budget=None, provider=None).decide(...)`: one explicit logical request,
  identity-bound candidate index or valid null, never arbitrary backend JSON/world writes.
  Runtime **must inject the same SharedBudget into every facade** in its continuous session.
- Shared concurrency at most 2, run actual-attempt ceiling 100, retry included. Agent cooldown
  at least 30 simulation seconds; topic dedup per run/agent. Queue waits do not count attempts.
- Entire facade deadline 13.5 seconds maximum (including queue/backoff), reserving Bridge margin;
  at most one 0.5-second retry for connection/429/5xx when sufficient time remains. Explicit
  SDK retry settings: OpenAI/Anthropic `max_retries=0`; Google `HttpRetryOptions(attempts=1)`.
- Output token request parameter at most 300; system+user input at most 12,000 characters.
  Only optional top-level context `memory`/`memories`/`messages` arrays are pruned oldest first;
  identity, topic, candidates and all other required fields are retained or call is rejected.
- Every started attempt gets the unchanged 15-field `LLMCallRecord` even on cancellation.
  Known usage survives invalid output; unknown stays None. Service-accepted simulation time
  remains None here: only the runtime/authoritative Service can confirm model-command acceptance.
  Google cache/thought/total, Anthropic cache and OpenAI cache native details are separately
  available from `native_usage_for`; not added to the 15-field legacy record or treated as money.
- No prompt/reply/error body/header/key persistence; only normalized reason codes. Injected
  providers are a trusted testing seam and bypass production credential/dependency preflight.

## Current evidence (2026-12-11, initial run)

Actual environment: project `.venv`, Python 3.13.16, Pydantic 2.11.4, pytest 9.2.0, httpx 0.28.1.
No Python 3.11 runtime verification is claimed.

1. `python -B -m pytest -s -p no:cacheprovider tests/test_llm_core.py`:
   **50 passed / 1 setup error**. The error was pytest's default temporary directory enumeration
   denied by Windows (`.../Temp/dsh-i7hg0f/pytest-of-27865`), before the config test body.
   No permission repair, escalation or denied-operation rerouting was performed by this worker.
2. Independent non-temp tests:
   `python -B -m pytest -s -p no:cacheprovider tests/test_llm_core.py tests/test_llm_sdk_transports.py -k 'not default_off_alias_and_config'`:
   **54 passed / 24 skipped / 1 deselected** after expanding actual 100-attempt/shared-driver,
   retry-whitelist and credential-rejection coverage. All 24 SDK transport tests skipped because all three
   SDK packages were absent then. This is not SDK protocol validation success.
3. Three official SDK adapters and controlled `httpx.MockTransport` tests are present. SDK
   installation/version locking is the Lead's separate authorized task. Update this evidence
   only after actual installed-SDK tests; no SDK was installed by this worker.

## Explicit non-claims

No real/paid model calls, world mutations, persistent cross-process ledger, formal experiment,
provider pricing guarantee, true monetary cap, gateway-wide parameter compatibility, Azure,
Bedrock, Vertex, front-end work, dependency edits, or Git operations. Config preview and valid
Mock/transport results must not be presented as paid API success. Runtime Bridge/Service
lifecycle/revalidation and request-id idempotence are separate integration responsibilities.
