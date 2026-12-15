"""Tiny HTTP client wrapper holding the request timeout."""


class Client:
    def __init__(self, request_timeout=30, retries=0):
        self.request_timeout = request_timeout
        self.retries = retries

    def describe(self):
        return f"timeout={self.request_timeout}s retries={self.retries}"
