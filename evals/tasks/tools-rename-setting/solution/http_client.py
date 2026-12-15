"""Tiny HTTP client wrapper holding the request timeout."""


class Client:
    def __init__(self, timeout_ms=30000, retries=0):
        self.timeout_ms = timeout_ms
        self.retries = retries

    def describe(self):
        return f"timeout={self.timeout_ms}ms retries={self.retries}"
