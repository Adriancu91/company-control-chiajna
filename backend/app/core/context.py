"""Per-request context (request id, client ip, user agent) for audit records."""

import uuid
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class RequestContext:
    request_id: str
    ip: str | None = None
    user_agent: str | None = None


_ctx: ContextVar[RequestContext | None] = ContextVar("request_ctx", default=None)


def set_context(ctx: RequestContext) -> None:
    _ctx.set(ctx)


def get_context() -> RequestContext:
    ctx = _ctx.get()
    if ctx is None:
        ctx = RequestContext(request_id=uuid.uuid4().hex)
        _ctx.set(ctx)
    return ctx
