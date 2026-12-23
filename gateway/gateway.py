import base64
import hashlib
import hmac
import json
import os
import re
import time
from flask import Flask, Response, abort, request
import requests

app = Flask(__name__)
SECRET = os.environ.get("SHOPLAB_GATEWAY_SECRET", "")
SAFE_ID = re.compile(r"^[0-9]{1,12}$")
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length"}

def verify(token):
    if len(SECRET) < 32 or "." not in token:
        abort(403)
    payload, signature = token.rsplit(".", 1)
    expected = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        abort(403)
    try:
        raw = payload + "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(raw.encode()))
    except Exception:
        abort(403)
    if not SAFE_ID.fullmatch(str(claims.get("uid", ""))) or claims.get("cid") != "web-starter" or int(claims.get("exp", 0)) < int(time.time()):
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
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS and k.lower() != "cookie"}
    try:
        upstream = requests.request(request.method, target, headers=headers, data=request.get_data(), allow_redirects=False, timeout=(3, 20), stream=True)
    except requests.RequestException:
        abort(502)
    response = Response(upstream.iter_content(chunk_size=8192), status=upstream.status_code)
    for key, value in upstream.headers.items():
        if key.lower() not in HOP_HEADERS and key.lower() not in {"content-encoding"}:
            response.headers[key] = value
    response.headers["Cache-Control"] = "no-store"
    upstream.close()
    return response

@app.get("/health")
def health():
    return {"status": "ok", "service": "shoplab-local-gateway"}

if __name__ == "__main__":
    if len(SECRET) < 32:
        raise RuntimeError("SHOPLAB_GATEWAY_SECRET must contain at least 32 characters")
    app.run(host="0.0.0.0", port=8080, debug=False)
