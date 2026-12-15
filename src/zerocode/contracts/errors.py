class ProviderError(Exception):
    pass


class RateLimited(ProviderError):
    def __init__(self, retry_after: float = 30.0) -> None:
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


class ProviderDown(ProviderError):
    pass


class AllProvidersFailed(Exception):
    pass
