"""Compare the Blood demo server with the same server in Python FastMCP.

    python bench/run.py --blood bin/demo --python path/to/python [--seconds 5] [--rounds 3]

The server runs on CPU 0 and the load on CPU 1. Rounds alternate between the
servers, and each number is the median. Needs Linux and wrk; the client test
also needs fastmcp in the Python running this file.
"""

import argparse
import asyncio
import json
import os
import re
import socket
import statistics
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
CASES = {
    "tools/call": ("tools/call", {"name": "add", "arguments": {"a": 2, "b": 3}}, "add"),
    "tools/list": ("tools/list", {}, None),
    "resources/read": ("resources/read", {"uri": "users://42/profile"}, "users://42/profile"),
}


def request(case):
    method, params, name = CASES[case]
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {**params, "_meta": META}}
    headers = {
        "content-type": "application/json",
        "accept": "application/json, text/event-stream",
        "mcp-protocol-version": "2026-07-28",
        "mcp-method": method,
    }
    if name:
        headers["mcp-name"] = name
    return json.dumps(body), headers


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def post(port, case):
    body, headers = request(case)
    r = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", body.encode(), headers)
    with urllib.request.urlopen(r, timeout=5) as answer:
        return json.load(answer)


class Server:
    def __init__(self, command):
        self.port = free_port()
        began = time.perf_counter()
        self.process = subprocess.Popen(
            ["taskset", "-c", "0", *command, "http", str(self.port)], stderr=subprocess.DEVNULL
        )
        while True:
            try:
                post(self.port, "tools/call")
                break
            except OSError:
                if time.perf_counter() - began > 30:
                    raise
                time.sleep(0.001)
        self.startup_ms = (time.perf_counter() - began) * 1000

    def rss_mb(self):
        status = Path(f"/proc/{self.process.pid}/status").read_text()
        return int(re.search(r"VmRSS:\s+(\d+)", status)[1]) / 1024

    def cpu_s(self):
        fields = Path(f"/proc/{self.process.pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")

    def stop(self):
        self.process.terminate()
        self.process.wait()


def wrk(port, case, connections, seconds):
    body, headers = request(case)
    lines = ['wrk.method = "POST"', f"wrk.body = {json.dumps(body)}"]
    lines += [f"wrk.headers[{json.dumps(k)}] = {json.dumps(v)}" for k, v in headers.items()]
    lines.append(
        "done = function(s, l, r) io.write(string.format('R %f %f %f %d\\n', "
        "s.requests / s.duration * 1e6, l:percentile(50), l:percentile(99), "
        "s.errors.status + s.errors.read + s.errors.write + s.errors.timeout)) end"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".lua") as script:
        script.write("\n".join(lines))
        script.flush()
        out = subprocess.run(
            ["taskset", "-c", "1", "wrk", "-t1", f"-c{connections}", f"-d{seconds}s",
             "-s", script.name, f"http://127.0.0.1:{port}/mcp"],
            capture_output=True, text=True, check=True,
        ).stdout
    rps, p50, p99, errors = re.search(r"^R (\S+) (\S+) (\S+) (\d+)$", out, re.M).groups()
    if int(errors):
        raise RuntimeError(f"{errors} failed requests\n{out}")
    return float(rps), float(p50), float(p99)


def stdio(command, count):
    """Calls per second over stdin and stdout, waiting for each answer."""
    process = subprocess.Popen(
        ["taskset", "-c", "0", *command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    line = request("tools/call")[0].encode() + b"\n"

    def ask():
        process.stdin.write(line)
        process.stdin.flush()
        assert b'"structuredContent":{"result":5}' in process.stdout.readline()

    for _ in range(200):
        ask()
    began = time.perf_counter()
    for _ in range(count):
        ask()
    took = time.perf_counter() - began
    process.stdin.close()
    process.wait()
    return count / took


async def official_client(port, count):
    """Milliseconds per call as a FastMCP Python client sees it."""
    from fastmcp import Client

    async with Client(f"http://127.0.0.1:{port}/mcp") as client:
        for _ in range(50):
            await client.call_tool("add", {"a": 2, "b": 3})
        began = time.perf_counter()
        for _ in range(count):
            result = await client.call_tool("add", {"a": 2, "b": 3})
        took = time.perf_counter() - began
        assert result.data == 5
    return took / count * 1000


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blood", required=True)
    parser.add_argument("--python", required=True)
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    commands = {
        "blood": [os.path.abspath(args.blood)],
        "python": [args.python, str(HERE / "server.py")],
    }
    stdio_command = {"blood": commands["blood"], "python": [*commands["python"], "stdio"]}
    os.sched_setaffinity(0, {1})
    seen = {key: {} for key in commands}

    def note(key, name, value):
        seen[key].setdefault(name, []).append(value)

    for _ in range(args.rounds):
        for key, command in commands.items():
            server = Server(command)
            note(key, "startup ms", server.startup_ms)
            note(key, "idle MB", server.rss_mb())
            for case in CASES:
                assert "result" in post(server.port, case)
                wrk(server.port, case, 32, 1)
                for connections in (1, 32):
                    rps, p50, p99 = wrk(server.port, case, connections, args.seconds)
                    note(key, f"{case} c={connections} req/s", rps)
                    note(key, f"{case} c={connections} p50 us", p50)
                    note(key, f"{case} c={connections} p99 us", p99)
            before = server.cpu_s()
            rps, _, _ = wrk(server.port, "tools/call", 32, args.seconds)
            note(key, "CPU us per call", (server.cpu_s() - before) / (rps * args.seconds) * 1e6)
            note(key, "loaded MB", server.rss_mb())
            note(key, "official client ms per call", asyncio.run(official_client(server.port, 500)))
            server.stop()
            note(key, "stdio calls/s", stdio(stdio_command[key], 3000 if key == "python" else 30000))

    rows = {}
    for name in seen["blood"]:
        b, p = (statistics.median(seen[key][name]) for key in ("blood", "python"))
        more_is_better = name.endswith("/s")
        rows[name] = {"blood": b, "python": p, "times": b / p if more_is_better else p / b}
        print(f"{name:36} {b:12.2f} {p:12.2f} {rows[name]['times']:8.1f}x")
    if args.out:
        args.out.write_text(json.dumps({"median": rows, "rounds": seen}, indent=1) + "\n")


if __name__ == "__main__":
    main()
