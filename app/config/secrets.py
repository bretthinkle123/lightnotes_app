"""The single secrets facade — the only module in this codebase that reads a
runtime credential.

Business logic must always call ``get_secret(name)`` here, never
``os.environ`` directly (see code-standards + secrets-management). For this
personal-use deployment the facade reads from the process environment, which
the secrets-management skill explicitly permits for personal use; the
documented production alternative is to swap the read inside this facade for
an AWS Secrets Manager / SSM Parameter Store lookup — call sites never change
because they only ever see ``get_secret()``.
"""

import os


class SecretNotConfiguredError(RuntimeError):
    """Raised when a required secret is absent or blank in the environment.

    Callers must let this propagate to a domain-level error (e.g. the
    ``/analyze`` route maps it to a 503 envelope) rather than catching it to
    fall back to a hardcoded default.
    """


def get_secret(name: str) -> str:
    """Return the named secret's value, failing loudly if it is unset or blank.

    Args:
        name: The environment variable / secret name (e.g. ``ANTHROPIC_API_KEY``).

    Returns:
        The secret's value.

    Raises:
        SecretNotConfiguredError: If the secret is absent from the environment
            or is an empty string — an empty string is never a valid secret.
    """
    value = os.environ.get(name)
    if not value:
        raise SecretNotConfiguredError(
            f"Secret '{name}' is not configured. Set it in the environment "
            "(or the production secrets store behind this facade) before "
            "starting the app."
        )
    return value
