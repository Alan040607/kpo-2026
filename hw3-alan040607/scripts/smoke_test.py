"""Real HTTP test of three independent processes. No Docker required."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    ports = {service: free_port() for service in ("store", "analysis", "gateway")}
    processes = {}
    with tempfile.TemporaryDirectory(prefix="vyshbuild-") as temp:
        def start(service):
            env = dict(os.environ, DATA_DIR=str(Path(temp) / service),
                       STORE_URL=f"http://127.0.0.1:{ports['store']}",
                       ANALYSIS_URL=f"http://127.0.0.1:{ports['analysis']}")
            processes[service] = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", f"{service}.main:app", "--host", "127.0.0.1", "--port", str(ports[service])],
                cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(100):
                try:
                    if httpx.get(f"http://127.0.0.1:{ports[service]}/health", timeout=1).status_code == 200:
                        return
                except httpx.RequestError:
                    pass
                if processes[service].poll() is not None:
                    raise RuntimeError(f"{service} failed to start")
                time.sleep(0.1)
            raise RuntimeError(f"{service} startup timeout")

        def stop(service):
            process = processes[service]
            process.terminate()
            process.wait(timeout=10)

        try:
            for service in ports:
                start(service)
            with httpx.Client(base_url=f"http://127.0.0.1:{ports['gateway']}", timeout=40) as client:
                def submit(data=b"print('hello')"):
                    return client.post("/submissions", data={"student": "Smoke student", "assignment_id": "HW-3"},
                                       files={"file": ("main.py", data)})
                response = submit()
                assert response.status_code == 201, response.text
                saved = response.json()["submission"]
                assert saved["status"] == "passed"
                assert submit(b"x=").json()["submission"]["status"] == "failed"
                zipped = (ROOT / "examples/valid_project.zip").read_bytes()
                assert client.post("/submissions", data={"student": "Zip student", "assignment_id": "HW-3"},
                                   files={"file": ("project.zip", zipped)}).json()["report"]["success"]
                assert client.get("/ui/assignments/HW-3").status_code == 200
                assert client.get('/artifacts/' + saved['artifact_id']).content == b"print('hello')"
                stop("analysis")
                failed = submit()
                assert failed.status_code == 503, failed.text
                assert failed.json()["detail"]["artifact_id"]
                degraded = client.get("/assignments/HW-3/reports").json()
                assert degraded["warnings"] and degraded["summary"]["total"] == 4
                start("analysis")
                stop("store")
                assert submit().status_code == 503
                start("store")
                for service in ("gateway", "analysis", "store"):
                    stop(service)
                for service in ports:
                    start(service)
                assert client.get('/reports/' + saved['report_id']).json()["success"]
                assert client.get('/artifacts/' + saved['artifact_id']).content == b"print('hello')"
                assert client.get('/submissions/' + saved['id']).json()["status"] == "passed"
                assert client.get("/assignments/HW-3/reports").json()["summary"]["total"] == 5
                assert submit().status_code == 201
            print("PASS: real HTTP, Python/ZIP, UI, download, service failures, recovery, persistence")
        finally:
            for process in processes.values():
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)


if __name__ == "__main__":
    main()
