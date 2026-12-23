import base64
import hashlib
import hmac
import json
import os
import re
import time
from flask import Flask, Response, abort, request, stream_with_context
import requests

app = Flask(__name__)
SECRET = os.environ.get("SHOPLAB_GATEWAY_SECRET", "")
if len(SECRET) < 32:
    raise RuntimeError("SHOPLAB_GATEWAY_SECRET must contain at least 32 characters")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
SAFE_ID = re.compile(r"^[0-9]{1,12}$")
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length"}

def verify(token):
    if len(token) > 2048 or "." not in token:
        abort(403)
    payload, signature = token.rsplit(".", 1)
    expected = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        abort(403)
    try:
        raw = payload + "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(raw.encode()))
        if not isinstance(claims, dict):
            abort(403)
        expiry = int(claims.get("exp", 0))
    except (ValueError, TypeError, json.JSONDecodeError):
        abort(403)
    if not SAFE_ID.fullmatch(str(claims.get("uid", ""))) or claims.get("cid") != "web-starter" or expiry < int(time.time()):
        abort(403)
    return str(claims["uid"])

@app.route("/lab/<token>/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@app.route("/lab/<token>/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def proxy(token, path):
    user_id = verify(token)
    # Fixed hostname pattern; the browser cannot select a host, port, or scheme.
    target = f"http://slab-{user_id}-web-starter:8000/{path}"
    if request.query_string:
        target += "?" + request.query_string.decode("latin-1")
    headers = {
        key: value for key, value in request.headers.items()
        if key.lower() not in HOP_HEADERS
        and key.lower() not in {"cookie", "host", "origin"}
    }
    try:
        upstream = requests.request(
            request.method, target, headers=headers, data=request.get_data(),
            allow_redirects=False, timeout=(3, 20), stream=True
        )
    except requests.RequestException:
        abort(502)

    declared_length = upstream.headers.get("Content-Length")
    if declared_length:
        try:
            if int(declared_length) > MAX_RESPONSE_BYTES:
                upstream.close()
                abort(502)
        except ValueError:
            upstream.close()
            abort(502)

    def body_stream():
        sent = 0
        try:
            for chunk in upstream.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                sent += len(chunk)
                if sent > MAX_RESPONSE_BYTES:
                    app.logger.warning("Target response exceeded gateway size limit")
                    break
                yield chunk
        finally:
            upstream.close()

    response = Response(
        stream_with_context(body_stream()),
        status=upstream.status_code,
        direct_passthrough=True,
    )
    for key, value in upstream.headers.items():
        lowered = key.lower()
        if lowered in HOP_HEADERS or lowered in {
            "content-encoding", "set-cookie", "access-control-allow-origin",
            "access-control-allow-credentials", "access-control-allow-headers",
            "access-control-allow-methods", "access-control-expose-headers",
        }:
            continue
        if lowered == "location":
            # Keep redirects inside the signed gateway path; never forward an
            # absolute redirect that could send the browser to an unrelated host.
            if value.startswith("/") and not value.startswith("//"):
                response.headers[key] = f"/lab/{token}{value}"
            continue
        response.headers[key] = value
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.call_on_close(upstream.close)
    return response

@app.get("/health")
def health():
    return {"status": "ok", "service": "shoplab-local-gateway"}

if __name__ == "__main__":
    if len(SECRET) < 32:
        raise RuntimeError("SHOPLAB_GATEWAY_SECRET must contain at least 32 characters")
    app.run(host="0.0.0.0", port=8080, debug=False)
