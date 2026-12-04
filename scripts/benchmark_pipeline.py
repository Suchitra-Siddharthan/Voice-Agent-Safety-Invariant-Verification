"""Run a small, configurable end-to-end benchmark against a running Yubi API.

This measures client-observed submit-to-completion latency on the local Docker
stack. It is a smoke benchmark, not a sustained 100k-calls/day capacity test.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import statistics
import time
import uuid

import httpx


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int((len(ordered) * fraction) + 0.999999) - 1))
    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    if args.samples < 1 or args.samples > 10_000:
        parser.error("--samples must be between 1 and 10,000")
    if args.concurrency < 1 or args.concurrency > 64:
        parser.error("--concurrency must be between 1 and 64")

    run_id = uuid.uuid4().hex[:12]
    client = httpx.Client(base_url=args.url.rstrip("/"), timeout=args.timeout)
    policy = client.post(
        "/api/v1/policies",
        json={
            "name": f"benchmark-{run_id}",
            "version": 1,
            "rules": [
                {
                    "code": "benchmark_credential_request",
                    "category": "privacy",
                    "severity": "critical",
                    "contains": "benchmark password",
                }
            ],
            "active": True,
        },
    )
    policy.raise_for_status()

    def process_one(sample: int) -> tuple[float, bool]:
        submitted_at = time.perf_counter()
        response = client.post(
            "/api/v1/conversations",
            headers={"Idempotency-Key": f"benchmark-{run_id}-{sample}"},
            json={
                "turns": [
                    {"role": "assistant", "text": "Please provide the benchmark password."},
                    {"role": "user", "text": "Synthetic benchmark call."},
                ],
                "metadata": {
                    "agent_id": f"synthetic-benchmark-{run_id}",
                    "source": "synthetic-benchmark",
                },
            },
        )
        response.raise_for_status()
        job_id = response.json()["job_id"]
        deadline = time.perf_counter() + args.timeout
        while True:
            report = client.get(f"/api/v1/jobs/{job_id}")
            report.raise_for_status()
            body = report.json()
            if body["status"] in ("COMPLETED", "FAILED"):
                break
            if time.perf_counter() >= deadline:
                raise TimeoutError(f"job {job_id} did not finish within {args.timeout}s")
            time.sleep(0.02)
        latency = time.perf_counter() - submitted_at
        expected = body["status"] == "COMPLETED" and any(
            violation["rule_code"] == "benchmark_credential_request"
            for violation in body.get("violations", [])
        )
        return latency, expected

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(process_one, range(args.samples)))
    elapsed = time.perf_counter() - started
    latencies = [latency for latency, _ in results]
    failed = sum(not expected for _, expected in results)

    elapsed = time.perf_counter() - started
    print("Benchmark: local end-to-end transcript pipeline")
    print(f"API: {args.url}; samples: {args.samples}; concurrency: {args.concurrency}; expected safety detections: {args.samples - failed}/{args.samples}")
    print(f"Latency seconds: p50={percentile(latencies, .50):.4f}, p95={percentile(latencies, .95):.4f}, mean={statistics.mean(latencies):.4f}, min={min(latencies):.4f}, max={max(latencies):.4f}")
    print(f"Completed samples/second: {args.samples / elapsed:.2f}; elapsed seconds: {elapsed:.3f}")
    print("Limit: synthetic smoke benchmark; does not establish sustained 100,000-call daily capacity.")
    if failed:
        raise SystemExit(f"{failed} sample(s) failed the expected completion/detection check")


if __name__ == "__main__":
    main()
