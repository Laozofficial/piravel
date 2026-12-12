"""Run the benchmark: each app in turn, alone, under the same load.

    python run.py            three rounds, results in results/results.json
    python run.py --rounds 1 --seconds 5     a quick look

Needs Docker. Every app is limited to two CPUs and 1 GB of memory, runs four workers, and talks
to the same PostgreSQL 16 server. wrk drives the load from its own container on the same network.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

NETWORK = "venom-bench_default"
STACKS = [
    {"key": "venom", "service": "venom", "label": "Venom (uvicorn, 4 workers)", "internal": "http://venom:8000", "host": "http://127.0.0.1:8101"},
    {"key": "laravel-octane", "service": "laravel-octane", "label": "Laravel Octane (Swoole, 4 workers)", "internal": "http://laravel-octane:8000", "host": "http://127.0.0.1:8102"},
    {"key": "laravel-fpm", "service": "laravel-fpm", "label": "Laravel (nginx + PHP-FPM, 16 workers)", "internal": "http://laravel-fpm:8080", "host": "http://127.0.0.1:8103"},
]
SCENARIOS = [
    {"key": "plaintext", "path": "/api/plaintext", "label": "Plain text", "detail": "A controller returns a string."},
    {"key": "json", "path": "/api/json", "label": "JSON", "detail": "A controller returns a small JSON object."},
    {"key": "db", "path": "/api/db", "label": "One row", "detail": "One user found by a random id through the ORM, returned as JSON."},
    {"key": "users", "path": "/api/users", "label": "Twenty rows", "detail": "Twenty users through the ORM, returned as JSON."},
    {"key": "page", "path": "/page", "label": "HTML page", "detail": "Twenty users rendered in a template that extends a layout."},
]


def run(*command: str, check: bool = True) -> str:
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode != 0:
        raise RuntimeError(f"{' '.join(command)}\n{done.stdout}\n{done.stderr}")
    return done.stdout + done.stderr


def waitUntilReady(url: str, seconds: int = 120) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                if response.status == 200:
                    return
        except Exception:  # noqa: BLE001  (not up yet)
            pass
        time.sleep(1)
    raise RuntimeError(f"{url} did not come up")


def milliseconds(text: str) -> float:
    number, unit = re.match(r"([\d.]+)(us|ms|s|m)", text).groups()
    return round(float(number) * {"us": 0.001, "ms": 1, "s": 1000, "m": 60000}[unit], 2)


def wrk(url: str, seconds: int, connections: int) -> dict:
    output = run("docker", "run", "--rm", "--network", NETWORK, "--cpus", "2", "williamyeh/wrk",
                 "-t2", f"-c{connections}", f"-d{seconds}s", "--latency", url)
    requestsPerSecond = float(re.search(r"Requests/sec:\s+([\d.]+)", output).group(1))
    failed = re.search(r"Non-2xx or 3xx responses:\s+(\d+)", output)
    socketErrors = re.search(r"Socket errors: connect (\d+), read (\d+), write (\d+), timeout (\d+)", output)
    return {
        "requests_per_second": requestsPerSecond,
        "latency_p50_ms": milliseconds(re.search(r"^\s+50%\s+(\S+)", output, re.MULTILINE).group(1)),
        "latency_p99_ms": milliseconds(re.search(r"^\s+99%\s+(\S+)", output, re.MULTILINE).group(1)),
        "failed_responses": int(failed.group(1)) if failed else 0,
        "socket_errors": sum(int(count) for count in socketErrors.groups()) if socketErrors else 0,
    }


def memoryInUse(service: str) -> str:
    container = run("docker", "compose", "ps", "-q", service).strip()
    return run("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", container).strip().split(" / ")[0]


def versions() -> dict:
    def inside(service: str, command: str) -> str:
        return run("docker", "compose", "run", "--rm", "-T", "--no-deps", "--entrypoint", "sh", service, "-c", command, check=False).strip()

    return {
        "python": inside("venom", "python --version").replace("Python ", ""),
        "venom": inside("venom", "pip show venom-framework | grep ^Version").replace("Version: ", ""),
        "venom_orm": inside("venom", "pip show venom-orm | grep ^Version").replace("Version: ", ""),
        "uvicorn": inside("venom", "pip show uvicorn | grep ^Version").replace("Version: ", ""),
        "php": inside("laravel-octane", "php -r 'echo PHP_VERSION;'"),
        "laravel": inside("laravel-octane", "php artisan --version").replace("Laravel Framework ", ""),
        "swoole": inside("laravel-octane", "php -r 'echo phpversion(\"swoole\");'"),
        "postgres": run("docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-tAc", "show server_version").strip(),
        "docker": run("docker", "version", "--format", "{{.Server.Version}}").strip(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--seconds", type=int, default=15)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--connections", type=int, default=64)
    options = parser.parse_args()

    run("docker", "compose", "up", "-d", "postgres")
    for stack in STACKS:
        run("docker", "compose", "stop", stack["service"], check=False)
    samples: dict = {stack["key"]: {scenario["key"]: [] for scenario in SCENARIOS} for stack in STACKS}
    memory: dict = {}
    for roundNumber in range(1, options.rounds + 1):
        for stack in STACKS:
            run("docker", "compose", "up", "-d", stack["service"])
            waitUntilReady(stack["host"] + "/api/users")
            for scenario in SCENARIOS:
                url = stack["internal"] + scenario["path"]
                wrk(url, options.warmup, options.connections)
                result = wrk(url, options.seconds, options.connections)
                samples[stack["key"]][scenario["key"]].append(result)
                print(f"round {roundNumber}  {stack['key']:<15} {scenario['key']:<10} {result['requests_per_second']:>9.0f} req/s  "
                      f"p50 {result['latency_p50_ms']} ms  p99 {result['latency_p99_ms']} ms  failed {result['failed_responses']}", flush=True)
            memory[stack["key"]] = memoryInUse(stack["service"])
            run("docker", "compose", "stop", stack["service"])

    results = {}
    for stack in STACKS:
        results[stack["key"]] = {}
        for scenario in SCENARIOS:
            runs = samples[stack["key"]][scenario["key"]]
            middle = sorted(runs, key=lambda item: item["requests_per_second"])[len(runs) // 2]
            results[stack["key"]][scenario["key"]] = {
                "requests_per_second": round(statistics.median(item["requests_per_second"] for item in runs)),
                "latency_p50_ms": middle["latency_p50_ms"],
                "latency_p99_ms": middle["latency_p99_ms"],
                "failed_responses": sum(item["failed_responses"] for item in runs),
                "socket_errors": sum(item["socket_errors"] for item in runs),
                "rounds": [round(item["requests_per_second"]) for item in runs],
            }
    report = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "settings": {"rounds": options.rounds, "seconds": options.seconds, "warmup_seconds": options.warmup,
                     "connections": options.connections, "cpus_per_app": 2, "memory_per_app": "1 GB",
                     "postgres_max_connections": 300},
        "versions": versions(),
        "stacks": [{"key": stack["key"], "label": stack["label"], "memory_after_load": memory.get(stack["key"])} for stack in STACKS],
        "scenarios": SCENARIOS,
        "results": results,
    }
    Path("results").mkdir(exist_ok=True)
    Path("results/results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Wrote results/results.json")


if __name__ == "__main__":
    sys.exit(main())
