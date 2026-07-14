# app/services/

The business logic behind `POST /analyze`: decode an upload into pixels, compute
objective metrics from those pixels, and turn the metrics into a Claude-written
four-vibe recipe.

## Modules

| File / module | Responsibility |
|---|---|
| `decode.py` | The only module that hands untrusted upload bytes to a native image decoder (Pillow for JPEG/PNG, rawpy/LibRaw for RAW). Enforces a read-time byte-size cap (`MAX_UPLOAD_BYTES`, 50 MB) and a pixel-count cap (`MAX_IMAGE_PIXELS`) **before** the expensive decode step, sanitizes the upload filename (`sanitize_filename`) to an anchored allowlist, and downscales the decoded array to `TARGET_LONG_EDGE_PX` (1024 px). |
| `metrics.py` | `compute_metrics(rgb)` — the four ported metric computations (exposure, contrast, white balance, sharpness) over a decoded/downscaled RGB array, computed once from a shared luma array. Its output (`ImageMetrics`, plain finite numbers) is the only thing that ever leaves the device toward Claude. Carries the Q1 deviation note: the reference implementation's exact formulas/constants were not retrievable, so these are standard, well-known proxy measures, documented in the module docstring. |
| `recipe.py` | Builds the Claude prompt from `ImageMetrics` plus the allowlisted `focal`/`light` shot context (never the image bytes or the raw filename), calls `anthropic_client.generate_recipe()` exactly once, and assembles the final `AnalysisResult` by adding the server-controlled `file`/`date` fields. |
| `anthropic_client.py` | The sole facade for the Anthropic SDK — the only module that imports `anthropic` or constructs an `anthropic.Anthropic` client. `generate_recipe()` makes one structured-output call (`client.messages.parse()`, model `claude-opus-4-8`, ~60 s timeout) constrained to the `RecipeResponse` schema. |

## Relationships

Call order from `app/routes/analyze.py` is fixed: `decode.decode_image` →
`metrics.compute_metrics` → `recipe.generate_analysis` (which calls
`anthropic_client.generate_recipe` internally). Metrics are computed exactly once
per request — all four vibes come from the one Claude call inside
`generate_analysis`, not four separate calls. `decode.py` and `metrics.py` never
import `anthropic_client.py`; only `recipe.py` sits at that boundary, which is what
makes "only derived metrics leave the device" a property of a single, auditable
module rather than something every caller has to remember.
