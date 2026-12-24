"""Tests for whoosh_modern middleware."""

import pytest

from whoosh_modern.middleware import (
    LoggingMiddleware,
    MiddlewarePipeline,
    RetryMiddleware,
)


class TestRetryMiddleware:
    def test_succeeds_on_first_attempt(self):
        middleware = RetryMiddleware(attempts=3)
        result = middleware.wrap(lambda: "success")()
        assert result == "success"

    def test_retries_on_failure(self):
        attempts = [0]

        def flaky():
            attempts[0] += 1
            if attempts[0] < 3:
                raise RuntimeError("fail")
            return "success"

        middleware = RetryMiddleware(attempts=3, backoff="none")
        wrapped = middleware.wrap(flaky)
        assert wrapped() == "success"
        assert attempts[0] == 3

    def test_raises_after_max_attempts(self):
        middleware = RetryMiddleware(attempts=2, backoff="none")

        def always_fail():
            raise RuntimeError("fail")

        wrapped = middleware.wrap(always_fail)
        with pytest.raises(RuntimeError):
            wrapped()


class TestLoggingMiddleware:
    def test_logs_success(self, caplog):
        import logging

        middleware = LoggingMiddleware(level=logging.INFO)
        wrapped = middleware.wrap(lambda: "ok")
        with caplog.at_level(logging.INFO):
            result = wrapped()
        assert result == "ok"
        assert "completed" in caplog.text

    def test_logs_failure(self, caplog):
        import logging

        middleware = LoggingMiddleware(level=logging.ERROR)

        def failing():
            raise RuntimeError("boom")

        wrapped = middleware.wrap(failing)
        with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError):
            wrapped()
        assert "failed" in caplog.text


class TestMiddlewarePipeline:
    def test_empty_pipeline_returns_result(self):
        pipeline = MiddlewarePipeline()
        result = pipeline.execute(lambda: "ok")
        assert result == "ok"

    def test_chains_middlewares(self):
        middleware = RetryMiddleware(attempts=3, backoff="none")
        pipeline = MiddlewarePipeline(middleware)
        result = pipeline.execute(lambda: "chained")
        assert result == "chained"
