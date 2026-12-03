"""Failures the runtime records instead of treating as a successful action."""


class LabError(Exception):
    """Base for expected lab failures."""


class PolicyDenied(LabError):
    def __init__(self, message: str, *, hard: bool = True):
        super().__init__(message)
        self.hard = hard


class UnconfirmedWrite(LabError):
    """The service refused a write that had no matching confirmation."""


class PayloadMismatch(LabError):
    """The same logical submit arrived with a different payload."""


class ResponseLost(LabError):
    """The service committed, then the response never reached the runtime."""


class UnknownOutcome(LabError):
    """The service cannot say whether the write landed. Do not guess."""


class TokenRejected(LabError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class TransitionError(LabError):
    """The status change is not one this lab allows."""
