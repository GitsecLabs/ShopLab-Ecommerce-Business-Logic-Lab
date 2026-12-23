import hmac
import os
import re
from flask import Flask, jsonify, request
import docker
from docker.errors import DockerException, NotFound, APIError

app = Flask(__name__)
TOKEN = os.environ.get("SHOPLAB_MANAGER_TOKEN", "")
DOCKER_HOST = os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
MAX_ACTIVE_PER_USER = 3
SAFE_ID = re.compile(r"^[a-zA-Z0-9_-]{1,48}$")

# Only images built and maintained by this repository may be launched.
CHALLENGES = {
    "web-starter": {
        "image": "shoplab/target-starter:1.0",
        "port": 8000,
        "memory": "128m",
        "nano_cpus": 500_000_000,
    }
}

def docker_client():
    return docker.DockerClient(base_url=DOCKER_HOST, timeout=12)

def authorized():
    supplied = request.headers.get("Authorization", "")
    expected = "Bearer " + TOKEN
    return bool(TOKEN) and hmac.compare_digest(supplied, expected)

@app.before_request
def protect_api():
    if request.path == "/health":
        return None
    if not authorized():
        return jsonify(error="Unauthorized"), 401

@app.get("/health")
def health():
    return jsonify(status="ok", service="shoplab-docker-manager")

def names(user_id, challenge_id):
    suffix = f"{user_id}-{challenge_id}"
    return "slab-" + suffix, "slabnet-" + suffix

def find_environment(client, user_id, challenge_id):
    labels = [f"shoplab.user={user_id}", f"shoplab.challenge={challenge_id}"]
    found = client.containers.list(all=True, filters={"label": labels})
    return found[0] if found else None

@app.post("/v1/environments/start")
def start_environment():
    data = request.get_json(silent=True) or {}
    user_id = str(data.get("user_id", ""))
    challenge_id = str(data.get("challenge_id", ""))
    if not SAFE_ID.fullmatch(user_id) or challenge_id not in CHALLENGES:
        return jsonify(error="Invalid user or challenge"), 400

    client = docker_client()
    existing = find_environment(client, user_id, challenge_id)
    if existing:
        if existing.status != "running":
            existing.start()
        try:
            client.networks.get(names(user_id, challenge_id)[1]).connect(client.containers.get("shoplab-gateway"), aliases=["shoplab-gateway"])
        except APIError:
            pass  # Already attached; the manager remains the only network controller.
        return jsonify(status="running", challenge_id=challenge_id,
                       container_id=existing.short_id, internal_host=existing.name,
                       internal_port=CHALLENGES[challenge_id]["port"], reused=True)

    user_labels = {"shoplab.user": user_id}
    active = client.containers.list(filters={"label": [f"shoplab.user={user_id}"]})
    if len(active) >= MAX_ACTIVE_PER_USER:
        return jsonify(error=f"Limit: {MAX_ACTIVE_PER_USER} active labs per demo user"), 429

    container_name, network_name = names(user_id, challenge_id)
    config = CHALLENGES[challenge_id]
    network = client.networks.create(
        network_name, driver="bridge", internal=True,
        labels={**user_labels, "shoplab.challenge": challenge_id}
    )
    container = None
    try:
        container = client.containers.create(
            image=config["image"],
            name=container_name,
            detach=True,
            network=network.name,
            user="10001:10001",
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            mem_limit=config["memory"],
            nano_cpus=config["nano_cpus"],
            pids_limit=64,
            tmpfs={"/tmp": "rw,noexec,nosuid,size=8m"},
            labels={**user_labels, "shoplab.challenge": challenge_id,
                    "shoplab.managed": "true"},
            restart_policy={"Name": "no"},
        )
        container.start()
        # The trusted localhost gateway joins only active target networks.
        gateway = client.containers.get("shoplab-gateway")
        network.connect(gateway, aliases=["shoplab-gateway"])
    except Exception:
        if container is not None:
            try:
                container.stop(timeout=2)
            except Exception:
                pass
            try:
                container.remove(force=True)
            except Exception:
                pass
        network.remove()
        raise

    return jsonify(status="running", challenge_id=challenge_id,
                   container_id=container.short_id, internal_host=container.name,
                   internal_port=config["port"], reused=False), 201

@app.get("/v1/environments/<user_id>")
def list_environments(user_id):
    if not SAFE_ID.fullmatch(user_id):
        return jsonify(error="Invalid user"), 400
    client = docker_client()
    containers = client.containers.list(
        all=True, filters={"label": [f"shoplab.user={user_id}", "shoplab.managed=true"]}
    )
    return jsonify(environments=[{
        "challenge_id": c.labels.get("shoplab.challenge", ""),
        "container_id": c.short_id,
        "status": c.status,
        "internal_host": c.name
    } for c in containers])

@app.delete("/v1/environments/<user_id>/<challenge_id>")
def stop_environment(user_id, challenge_id):
    if not SAFE_ID.fullmatch(user_id) or challenge_id not in CHALLENGES:
        return jsonify(error="Invalid user or challenge"), 400
    client = docker_client()
    container = find_environment(client, user_id, challenge_id)
    _, network_name = names(user_id, challenge_id)
    try:
        network = client.networks.get(network_name)
        try:
            network.disconnect(client.containers.get("shoplab-gateway"), force=True)
        except (NotFound, APIError):
            pass
        if container:
            container.stop(timeout=3)
            container.remove()
        network.remove()
    except NotFound:
        pass
    return jsonify(status="stopped", challenge_id=challenge_id)

@app.errorhandler(DockerException)
@app.errorhandler(APIError)
def docker_error(error):
    app.logger.exception("Docker manager operation failed")
    return jsonify(error="Docker operation failed. Confirm the approved challenge image is built and Docker is running."), 503

if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("SHOPLAB_MANAGER_TOKEN must be configured")
    app.run(host="0.0.0.0", port=8081, debug=False)
