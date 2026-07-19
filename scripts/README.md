# scripts/

Operational and CI-support scripts — nothing here is imported by `app/` at
runtime; these are run by a human or by the pipeline, never by the app process.

## Modules

| File / module | Responsibility |
|---|---|
| `seed_dev_user.py` | Creates one low-privilege test principal in the local Firebase Auth emulator and prints its uid + a ready-to-use `Authorization: Bearer <jwt>` header, so a human (or a DAST scanner, AC32) can exercise a protected route with `curl` without hand-crafting a JWT. Emulator-only by construction (AC32): every request targets `FIREBASE_AUTH_EMULATOR_HOST` (default `127.0.0.1:9099`, the same host `app/auth/firebase.py`/`firebase.json` use) over plain HTTP; the `key=demo-api-key` query parameter is a public, non-secret placeholder the emulator never validates. Imports no Admin SDK and never touches `app/config/secrets.py`. |
| `ci/` | Deterministic (zero-LLM) shell checks the pipeline's security/deployment stages invoke: `asvs-sast.sh` (Tier-1 deterministic ASVS 5.0.0 grep checks), `dast-review.sh` (tallies the ZAP passive-baseline report against a per-severity budget, advisory), `guard-source-markers.sh` (blocks a changed source tree that still carries an experimental/reverted-fix marker), `lockfile-check.sh` (dependency-manifest/lockfile drift + unpinned-version check), `store-compliance.sh` (deterministic app-store submission checks, N/A for this web-only project). Pre-existing from Feature 1; unchanged by Feature 2. |

## Relationships

`seed_dev_user.py` is a manual/DAST-support tool for exercising `/api/photos*` and
`/api/account` locally against a running emulator (`make auth`) — it has no
relationship to `scripts/ci/`, which is invoked by the pipeline's own agents
(security, deployment), not by a developer running the app. Neither directory's
scripts are imported by `app/`.
