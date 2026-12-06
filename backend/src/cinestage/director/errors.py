"""Director Core exception types."""


class DirectorIntentError(ValueError):
    """Raised when a Director Intent violates structural or semantic rules."""


class DirectorIntentSchemaError(DirectorIntentError):
    """Raised when an intent does not satisfy the published JSON Schema."""
