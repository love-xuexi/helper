from contextvars import ContextVar

from langchain_core.callbacks import BaseCallbackHandler

from app.wx_usage import record

request_key = ContextVar("wx_request_key", default=None)


class UsageCallback(BaseCallbackHandler):
    run_inline = True

    def on_llm_end(self, response, **kwargs):
        key = request_key.get()
        if key:
            message = response.generations[0][0].message
            record(key, getattr(message, "usage_metadata", None) or {})


class UsageContext:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        key = dict(scope.get("headers", [])).get(b"x-wx-request")
        if not key or len(key) != 48:
            return await self.app(scope, receive, send)
        token = request_key.set(key.decode("ascii", "ignore"))
        try:
            await self.app(scope, receive, send)
        finally:
            request_key.reset(token)
