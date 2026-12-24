"""Conservative single-user resource budgets, independent of request payloads."""

from dataclasses import dataclass, fields

MAX_BODY_BYTES = 2_000_000
MAX_CSV_FIELD_CHARS = 131_072
BODY_TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class ResourceLimits:
    max_datasets: int = 100
    max_runs: int = 500
    max_total_bytes: int = 256 * 1024 * 1024
    max_concurrent_jobs: int = 2

    def __post_init__(self):
        if any(type(getattr(self, field.name)) is not int or getattr(self, field.name) < 1 for field in fields(self)):
            raise ValueError("Resource budgets must be positive integers.")
