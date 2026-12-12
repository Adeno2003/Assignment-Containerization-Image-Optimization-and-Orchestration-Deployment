"""Measure local image size and compare the actual executable and HTTP results."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

BASE = "parcel-desk:baseline"
SMALL = "parcel-desk:v1"
out = Path("qa-output")
out.mkdir(exist_ok=True)


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def get(url):
    with urlopen(url, timeout=3) as res:
        assert res.status == 200
        return json.load(res)


def inspect(tag, tmp, label):
    info = json.loads(docker("image", "inspect", tag))[0]
    assert info["Config"]["User"] == "65532:65532"
    cid = docker("create", tag)
    try:
        binary = tmp / label
        docker("cp", f"{cid}:/parcel", str(binary))
        checksum = hashlib.sha256(binary.read_bytes()).hexdigest()
    finally:
        docker("rm", cid)
    return {"bytes": info["Size"], "sha256": checksum}


with tempfile.TemporaryDirectory() as folder:
    baseline = inspect(BASE, Path(folder), "baseline")
    optimized = inspect(SMALL, Path(folder), "optimized")
assert baseline["sha256"] == optimized["sha256"], "Image executables differ"
saving = 1 - optimized["bytes"] / baseline["bytes"]
assert saving > .50, "Expected the runtime-only image to be at least half as small"
expected = {"zone": "regional", "grams": 750, "blocks": 2, "base_cents": 500,
            "per_block_cents": 100, "total_cents": 700}
cid = docker("run", "-d", "-p", "127.0.0.1::8080", BASE)
try:
    host = docker("port", cid, "8080/tcp").splitlines()[0]
    for _ in range(30):
        try:
            if get(f"http://{host}/healthz") == {"status": "ok"}:
                break
        except (URLError, TimeoutError):
            time.sleep(.2)
    path = "/api/estimate?zone=regional&grams=750"
    assert get("http://" + host + path) == expected
    assert get("http://127.0.0.1:" + os.getenv("HOST_PORT", "8080") + path) == expected
finally:
    docker("rm", "-f", cid)
result = {"baseline": baseline, "optimized": optimized,
          "reduction_percent": round(100 * saving, 2), "verified_estimate_cents": 700}
print(json.dumps(result), flush=True)
(out / "images.json").write_text(json.dumps(result, indent=2) + "\n")
