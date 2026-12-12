"""Approved retry whitelist. No repair requests, auth retries, or hidden loops."""


class RetryPolicy:
    def should_retry(self, error_code: str, attempt: int, context=None, *, remaining: float = 0,
                     max_retries: int = 1) -> bool:
        return (error_code in {"connection", "rate_limit", "server_error"}
                and 1 <= attempt <= min(max_retries, 1) and remaining > 0.5)
