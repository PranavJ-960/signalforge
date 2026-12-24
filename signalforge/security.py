"""Local HTTP boundary: bounded bodies, same-origin policy and safe failures."""

import asyncio
import json
import logging
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from .limits import BODY_TIMEOUT_SECONDS, MAX_BODY_BYTES

LOGGER = logging.getLogger("signalforge.security")
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
}


def normalized_origin(value):
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.path or parsed.query or parsed.fragment:
            return None
        return parsed.scheme.lower(), parsed.hostname.lower(), parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None


class LocalSecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def guarded_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers.update(SECURITY_HEADERS)
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        headers = Headers(scope=scope)
        origins = headers.getlist("origin")
        authority = headers.get("host", "")
        expected = normalized_origin(f'{scope.get("scheme", "http")}://{authority}')
        foreign_origin = bool(origins) and (len(origins) != 1 or normalized_origin(origins[0]) is None or normalized_origin(origins[0]) != expected)
        is_api = scope["path"].startswith("/api/")
        if len(headers.getlist("host")) != 1:
            return await JSONResponse({"detail": "A single valid Host header is required."}, status_code=400)(scope, receive, guarded_send)
        if (is_api or scope["method"] not in ("GET", "HEAD", "OPTIONS")) and (foreign_origin or (is_api and headers.get("sec-fetch-site") == "cross-site")):
            return await JSONResponse({"detail": "Cross-origin API access is not allowed."}, status_code=403)(scope, receive, guarded_send)
        try:
            await self.app(scope, receive, guarded_send)
        except Exception as exc:
            # Do not echo arbitrary exception messages, SQL, paths or request data.
            LOGGER.error("Request failed (%s); details withheld.", type(exc).__name__)
            if started:
                raise RuntimeError("Response stream failed after headers were sent.") from None
            await JSONResponse({"detail": "Internal research service error."}, status_code=500)(scope, receive, guarded_send)


class DuplicateJSONKey(ValueError):
    pass


def validate_json_depth(text):
    depth, quoted, escaped = 0, False, False
    for character in text:
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character in "[{":
            depth += 1
            if depth > 64:
                raise ValueError("JSON nesting exceeds the local service limit.")
        elif character in "]}":
            depth -= 1


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJSONKey()
        result[key] = value
    return result


class BodyLimitMiddleware:
    """Bytearray accumulation bounds memory even for many tiny/empty frames."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        lengths = headers.getlist("content-length")

        async def reject(status, detail):
            await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send)

        if len(lengths) > 1 or (lengths and (not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0]) > 10)):
            return await reject(400, "Invalid Content-Length header.")
        declared = int(lengths[0]) if lengths else None
        if declared is not None and declared > MAX_BODY_BYTES:
            return await reject(413, "Request exceeds the 2 MB limit.")
        if lengths and headers.get("transfer-encoding"):
            return await reject(400, "Ambiguous request framing.")
        if len(headers.getlist("content-type")) > 1 or len(headers.getlist("content-encoding")) > 1:
            return await reject(400, "Ambiguous request content headers.")
        body = bytearray()
        try:
            async with asyncio.timeout(BODY_TIMEOUT_SECONDS):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > MAX_BODY_BYTES:
                        return await reject(413, "Request exceeds the 2 MB limit.")
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
        except TimeoutError:
            return await reject(408, "Request body timed out.")
        if declared is not None and declared != len(body):
            return await reject(400, "Request body length does not match Content-Length.")
        if headers.get("content-encoding", "identity").lower() != "identity":
            return await reject(415, "Compressed request bodies are not supported.")
        if body and scope["path"].startswith("/api/") and scope["method"] in ("POST", "PUT", "PATCH"):
            content_type = headers.get("content-type", "").lower()
            media = content_type.split(";", 1)[0].strip()
            if media != "application/json" and not (media.startswith("application/") and media.endswith("+json")):
                return await reject(415, "Use application/json for API request bodies.")
            if "charset=" in content_type and content_type.split("charset=", 1)[1].split(";", 1)[0].strip(' "') not in ("utf-8", "utf8"):
                return await reject(415, "API request bodies must use UTF-8.")
            try:
                text = body.decode("utf-8-sig")
                validate_json_depth(text)
                json.loads(text, object_pairs_hook=unique_object)
            except DuplicateJSONKey:
                return await reject(422, "Duplicate JSON object keys are not allowed.")
            except (UnicodeDecodeError, ValueError, RecursionError):
                return await reject(400, "Malformed or excessively nested UTF-8 JSON body.")
        consumed = False

        async def replay():
            nonlocal consumed
            if not consumed:
                consumed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
