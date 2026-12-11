class ProviderError(Exception):
    """A single provider failed."""


class RateLimited(ProviderError):
    def __init__(self, retry_after: float = 30.0) -> None:
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


class ProviderDown(ProviderError):
    pass


class AllProvidersFailed(Exception):
    """Every provider in the chain failed or was blocked."""
