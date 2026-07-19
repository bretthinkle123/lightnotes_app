"""The single structlog logger facade — every module imports ``get_logger()``
from here; nothing else configures structlog directly.

Structured JSON to stdout (no cloud backend wired in Feature 1 — CloudWatch/
X-Ray/Sentry are the deferred deploy path; see the plan's Stack notes). The
``_redact`` processor scrubs sensitive fields centrally so no call site has to
remember to do it itself — by field name (a fixed set of credential-shaped
keys) and, separately, by the Anthropic key's own value shape (so a key
interpolated into a message string is still caught; see plan.md "Logging",
Change 1).
"""

import logging
import os
import re

import structlog

# Keys scrubbed regardless of casing — the credential-shaped fields named in
# the plan's Logging section, plus the common secret-shaped names so a new
# call site doesn't need its own redaction logic.
_REDACTED_KEYS = {
    "x-api-key",
    "authorization",
    "api_key",
    "anthropic_api_key",
    "password",
    "token",
    "secret",
    "cookie",
}

# Field-NAME redaction (above) misses the realistic leak the operator named
# as the #1 risk: a key interpolated directly into a message string (e.g.
# ``log.error(f"call failed with {key}")``) has no sensitive field name to
# match. This VALUE-SHAPE pass catches that case by scrubbing the key's own
# shape wherever it appears, in any string value — including the rendered
# ``event`` message itself. Real Anthropic keys are much longer than 20
# characters; the bound here is a conservative floor, not the exact length.
_ANTHROPIC_KEY_SHAPE_PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")


def _redact(_, __, event_dict):
    """Scrub sensitive data before a log line renders — by field NAME
    (a fixed marker replaces the whole value) and, separately, by VALUE
    SHAPE (an Anthropic-key-shaped substring is scrubbed out of any string
    value, wherever it appears in that string).

    Field-name matching is case-insensitive so ``X-API-Key``, ``x_api_key``,
    and ``ANTHROPIC_API_KEY`` are all caught by one rule. The value-shape
    pass is what catches a key interpolated into a message string — a case
    field-name matching structurally cannot reach.
    """
    for key, value in event_dict.items():
        if key.lower() in _REDACTED_KEYS:
            event_dict[key] = "[REDACTED]"
        elif isinstance(value, str) and _ANTHROPIC_KEY_SHAPE_PATTERN.search(value):
            event_dict[key] = _ANTHROPIC_KEY_SHAPE_PATTERN.sub("[REDACTED]", value)
    return event_dict


structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,  # request-scoped fields (requestId, traceId)
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        _redact,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(
        logging.getLevelName(os.environ.get("LOG_LEVEL", "INFO"))
    ),
)


def get_logger():
    """Return the configured structlog logger, bound with the service name."""
    return structlog.get_logger(service=os.environ.get("SERVICE_NAME", "lightnotes"))
