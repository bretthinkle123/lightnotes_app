# Finding ledger — LightNotes

Verifier-confirmed code-review findings the human deferred (and any later triaged incidents).
Each row records what escaped, why, and the action taken. `action` must be a concrete decision.

| feature | finding | class | escaped-because | action |
|---------|---------|-------|-----------------|--------|
| feature-1 | `app/static/app.js:873` — a 2xx `/analyze` response with a non-JSON body becomes `{}` and crashes the results render instead of showing the error state | correctness/robustness (review-tagged cleanup) | no JS test lane; only reachable if the backend returns 200 with a malformed body (backend is structured-output validated, so not currently reachable) | accepted:defer — low reachability (backend guarantees JSON on 2xx); add a `body.vibes` guard + a served-`/` robustness check in a follow-up |
| feature-1 | `app/services/anthropic_client.py:37` — a fresh `anthropic.Anthropic` client (+ httpx pool) is built per `/analyze` request | efficiency | no perf budget declared (perf.status n/a); single-process personal-use app, low traffic | accepted:defer — cache a module-level client keyed on the resolved secret in a follow-up; negligible at personal-use volume |
| feature-1 | `app/routes/analyze.py:99` — `ANTHROPIC_API_KEY` resolved twice per request (fail-closed pre-check + inside `generate_recipe`) | efficiency | env-based secret facade makes the double read free today; only costs when swapped to remote SSM | accepted:defer — thread the resolved key from the pre-check into `generate_recipe` when/if the facade becomes a remote lookup |
