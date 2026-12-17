"""Service-layer exceptions, translated to HTTP status codes in the API
routes layer (never raised as raw HTTPException from inside a service, so
services stay usable from the worker/tests without a FastAPI context)."""


class ServiceError(Exception):
    """Base class for all service-layer errors."""


class NotFoundError(ServiceError):
    """The requested entity does not exist."""


class ConflictError(ServiceError):
    """The requested operation conflicts with current state (e.g. a seat
    that is no longer available, or a reservation that is no longer
    active)."""


class ValidationError(ServiceError):
    """The request is well-formed but semantically invalid (e.g. seat_ids
    belonging to a different event)."""
