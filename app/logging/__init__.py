"""The single structlog logger facade — every module imports ``get_logger()``
from here; nothing else configures structlog directly.

Structured JSON to stdout (no cloud backend wired in Feature 1 — CloudWatch/
X-Ray/Sentry are the deferred deploy path; see the plan's Stack notes). The
``_redact`` processor scrubs sensitive fields centrally so no call site has to
remember to do it itself.
"""

import logging
import os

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


def _redact(_, __, event_dict):
    """Replace any sensitive field's value with a fixed marker before render.

    Matching is case-insensitive on the key name so ``X-API-Key``,
    ``x_api_key``, and ``ANTHROPIC_API_KEY`` are all caught by one rule.
    """
    for key in list(event_dict):
        if key.lower() in _REDACTED_KEYS:
            event_dict[key] = "[REDACTED]"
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
