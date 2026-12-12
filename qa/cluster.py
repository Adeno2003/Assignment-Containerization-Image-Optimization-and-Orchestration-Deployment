"""Exercise only the dedicated kind lab namespace. Start with the v1 Deployment."""
import json
from pathlib import Path
import subprocess
import threading
import time

CTX = "kind-parcel-lab"
NS = "parcel-lab-qa"
APP = "parcel-desk"
BASE = "http://parcel-desk"
results = {}


def kube(*args):
    return subprocess.check_output(
        ["kubectl", "--context", CTX, "-n", NS, *args], text=True, timeout=150
    ).strip()


def rollout():
    kube("rollout", "status", "deployment/" + APP, "--timeout=120s")


def check(name, value):
    print("PASS", name, value, flush=True)
    results[name] = value


def service(path):
    return json.loads(kube("exec", "parcel-client", "--", "wget", "-q", "-T", "3", "-O", "-", BASE + path))


def replicas(count, excluding=None):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        pods = json.loads(kube("get", "pods", "-l", "app=" + APP, "-o", "json"))["items"]
        live = [p for p in pods if not p["metadata"].get("deletionTimestamp")]
        ready = [p for p in live if any(c["type"] == "Ready" and c["status"] == "True"
                                       for c in p["status"].get("conditions", []))]
        names = sorted(p["metadata"]["name"] for p in ready)
        if len(live) == len(ready) == count and excluding not in names:
            return names
        time.sleep(.5)
    raise AssertionError("Expected %d ready replicas" % count)


def check_version(expected):
    # Endpoints can take a moment to reflect a completed rollout.
    for _ in range(15):
        info = service("/api/info")
        if info["version"] == expected:
            return info
        time.sleep(.3)
    raise AssertionError(f"Service did not report version {expected}")


rollout()
check("initial_replicas", replicas(2))
assert service("/healthz") == {"status": "ok"}
assert service("/readyz") == {"status": "ready"}
assert service("/api/estimate?grams=750&zone=regional")["total_cents"] == 700
check("service_v1", check_version("v1"))
kube("scale", "deployment/" + APP, "--replicas=3")
names = replicas(3)
check("scaled_replicas", names)
old = names[0]
kube("delete", "pod", old, "--wait=true", "--timeout=60s")
new = replicas(3, excluding=old)
assert len(set(new) - set(names)) == 1
check("replacement", {"deleted": old, "new": next(iter(set(new) - set(names)))})
kube("scale", "deployment/" + APP, "--replicas=2")
replicas(2)

samples, errors = [], []
stop = threading.Event()
first = threading.Event()


def sample():
    while not stop.is_set():
        try:
            samples.append(service("/api/info")["version"])
        except Exception as error:
            errors.append(str(error))
        first.set()
        stop.wait(.25)


thread = threading.Thread(target=sample)
thread.start()
try:
    assert first.wait(10)
    kube("set", "image", "deployment/" + APP, "web=parcel-desk:v2")
    rollout()
    replicas(2)
    check("rolled_forward", check_version("v2"))
    kube("rollout", "undo", "deployment/" + APP)
    rollout()
    replicas(2)
    check("rolled_back", check_version("v1"))
finally:
    stop.set()
    thread.join(timeout=15)
assert not thread.is_alive()
assert not errors and {"v1", "v2"} == set(samples), (errors, samples)
check("service_samples", {"successful": len(samples), "errors": len(errors), "versions": sorted(set(samples))})
out = Path("qa-output")
out.mkdir(exist_ok=True)
(out / "cluster.json").write_text(json.dumps(results, indent=2) + "\n")
