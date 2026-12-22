class ServiceError(Exception):
    # One exception type for every rule violation, carrying the HTTP facts with it.
    def __init__(self, code: str, message: str, status: int = 400, field: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.field = field
