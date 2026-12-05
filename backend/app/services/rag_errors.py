class RagError(Exception):
    def __init__(self, code: str, status: int = 503, *, retry_after: int | None = None):
        self.code = code
        self.status = status
        self.retry_after = retry_after
        super().__init__(code)
