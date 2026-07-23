# LightNotes — the whole clone-and-run path in three targets. `make auth` is
# the "one trivial local step" plan.md's Auth section promises: start the
# local Firebase Auth emulator so sign-in and every protected route work,
# entirely offline and at zero cost.

# PINNED, not a floating `npx -y firebase-tools` (plan.md Open question O2 /
# AC33): a floating invocation makes "clone and run" non-reproducible over
# time — npx would silently pick up whatever the newest firebase-tools
# happens to be on the day a stranger runs this. Resolved at T3 build time
# via `npm view firebase-tools versions --json` + `npm view firebase-tools
# time --json`: the newest STABLE (non-prerelease) release that is >= 30
# days old as of the build date (2026-07-18) is 15.22.0 (released
# 2026-06-18 — the dependency-audit-policy cooldown window, so a just-shipped
# release with unvetted fixes/regressions isn't pinned).
FIREBASE_TOOLS_VERSION := 15.22.0

.PHONY: auth run test e2e

auth:
	npx -y firebase-tools@$(FIREBASE_TOOLS_VERSION) emulators:start --only auth --project demo-lightnotes

run:
	.venv/bin/python -m uvicorn app.main:app --port 8000

test:
	.venv/bin/python -m pytest --cov=app

# feature-3-analysis-flow: the repo's first browser-level (Playwright)
# regression lane (plan.md "Test strategy — the E2E lane", O2 resolved —
# ships now, CI wiring deferred as an opt-in follow-up). Requires the
# @playwright/test devDependency (`npm install`, exact-pinned 1.61.1 per O3)
# and the Chromium browser binary (`npx playwright install chromium`, a
# one-time local step — not run automatically by this target since it
# downloads a large binary). No Firebase emulator and no paid Claude key are
# needed: every spec stubs those two external boundaries itself.
e2e:
	npx playwright test
