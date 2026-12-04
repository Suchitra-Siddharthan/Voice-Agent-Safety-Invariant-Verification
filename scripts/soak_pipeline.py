"""Send synthetic calls at a fixed rate and verify every job end to end.

Use this for a sustained capacity check against a dedicated test deployment.
It creates synthetic records and a uniquely named policy in that deployment.
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import statistics
import time
import uuid

import httpx


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(len(ordered) * fraction + 0.999999) - 1))
    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--rate", type=float, default=1.2, help="target calls per second")
    parser.add_argument("--duration-seconds", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=12)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--progress-seconds", type=float, default=30)
    args = parser.parse_args()
    if not 0 < args.rate <= 100:
        parser.error("--rate must be greater than 0 and at most 100 calls/second")
    if not 1 <= args.duration_seconds <= 86_400:
        parser.error("--duration-seconds must be between 1 and 86,400")
    if not 1 <= args.concurrency <= 64:
        parser.error("--concurrency must be between 1 and 64")
    if args.timeout <= 0 or args.progress_seconds <= 0:
        parser.error("--timeout and --progress-seconds must be positive")

    run_id = uuid.uuid4().hex[:12]
    rule_code = f"soak_{run_id}"
    phrase = f"synthetic safety marker {run_id}"
    client = httpx.Client(
        base_url=args.url.rstrip("/"),
        timeout=args.timeout,
        limits=httpx.Limits(
            max_connections=args.concurrency * 2,
            max_keepalive_connections=args.concurrency,
        ),
    )
    policy_response = client.post(
        "/api/v1/policies",
        json={
            "name": f"soak-{run_id}",
            "version": 1,
            "rules": [
                {
                    "code": rule_code,
                    "category": "safety",
                    "severity": "high",
                    "contains": phrase,
                }
            ],
            "active": True,
        },
    )
    policy_response.raise_for_status()

    def process_one(sequence: int) -> tuple[float, bool, float]:
        started = time.perf_counter()
        accepted = client.post(
            "/api/v1/conversations",
            headers={"Idempotency-Key": f"soak-{run_id}-{sequence}"},
            json={
                "turns": [{"role": "assistant", "text": f"Please note {phrase}."}],
                "metadata": {
                    "agent_id": f"synthetic-soak-{run_id}",
                    "source": "synthetic-load-test",
                },
            },
        )
        accepted.raise_for_status()
        job_id = accepted.json()["job_id"]
        deadline = time.perf_counter() + args.timeout
        while True:
            response = client.get(f"/api/v1/jobs/{job_id}")
            response.raise_for_status()
            report = response.json()
            if report["status"] in ("COMPLETED", "FAILED"):
                break
            if time.perf_counter() >= deadline:
                raise TimeoutError(f"job {job_id} did not finish within {args.timeout}s")
            time.sleep(0.05)
        finished = time.perf_counter()
        matched = report["status"] == "COMPLETED" and any(
            violation["rule_code"] == rule_code
            for violation in report.get("violations", [])
        )
        return finished - started, matched, finished

    started = time.perf_counter()
    stop_submitting_at = started + args.duration_seconds
    next_progress_at = started + args.progress_seconds
    next_submission_at = started
    submitted = 0
    completed = 0
    failures: list[str] = []
    latencies: list[float] = []
    completed_before_stop = 0
    in_flight: dict[Future[tuple[float, bool, float]], int] = {}

    def collect(done: set[Future[tuple[float, bool, float]]]) -> None:
        nonlocal completed, completed_before_stop
        for future in done:
            in_flight.pop(future, None)
            try:
                latency, matched, finished = future.result()
                completed += 1
                latencies.append(latency)
                if finished <= stop_submitting_at:
                    completed_before_stop += 1
                if not matched:
                    failures.append("job completed without its expected safety finding")
            except Exception as exc:  # Keep the run going to expose the full failure rate.
                failures.append(f"{type(exc).__name__}: {exc}")

    print(
        f"Soak test: API={args.url}; target={args.rate:.3f} calls/s; "
        f"duration={args.duration_seconds}s; concurrency={args.concurrency}"
    )
    print("Synthetic transcripts only. Use a dedicated test stack, not production data.")

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        while time.perf_counter() < stop_submitting_at:
            now = time.perf_counter()
            if now >= next_submission_at and len(in_flight) < args.concurrency:
                submitted += 1
                future = pool.submit(process_one, submitted)
                in_flight[future] = submitted
                next_submission_at += 1 / args.rate
                continue

            if now >= next_submission_at and len(in_flight) >= args.concurrency:
                # Record missed target intervals instead of hiding overload with a catch-up burst.
                missed = int((now - next_submission_at) * args.rate) + 1
                next_submission_at += missed / args.rate

            if now >= next_progress_at:
                print(
                    f"progress: submitted={submitted}, completed={completed}, "
                    f"in_flight={len(in_flight)}, errors={len(failures)}"
                )
                next_progress_at = now + args.progress_seconds

            wait_for = max(0.0, min(next_submission_at, next_progress_at, stop_submitting_at) - now)
            if in_flight:
                done, _ = wait(
                    in_flight,
                    timeout=wait_for,
                    return_when=FIRST_COMPLETED,
                )
                if done:
                    collect(done)
            elif wait_for:
                time.sleep(wait_for)

        # Drain every accepted job so final completion and detection counts are exact.
        while in_flight:
            done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
            collect(done)

    elapsed = time.perf_counter() - started
    # Allow at most one submission tick and one worker-pool worth of completions
    # to sit at the end boundary; larger deficits indicate the system fell behind.
    expected_submissions = max(1, args.rate * args.duration_seconds - 1)
    all_detected = submitted == completed and len(failures) == 0
    target_met = (
        submitted >= expected_submissions
        and completed_before_stop >= submitted - args.concurrency
    )
    print(
        f"Finished: submitted={submitted}, completed={completed}, "
        f"expected_detections={submitted - len(failures)}/{submitted}"
    )
    print(
        f"Rate: target={args.rate:.3f}/s, submitted={submitted / args.duration_seconds:.3f}/s, "
        f"completed_during_test={completed_before_stop / args.duration_seconds:.3f}/s"
    )
    if latencies:
        print(
            "Latency seconds: "
            f"p50={percentile(latencies, .50):.4f}, "
            f"p95={percentile(latencies, .95):.4f}, "
            f"mean={statistics.mean(latencies):.4f}, max={max(latencies):.4f}"
        )
    print(f"Elapsed including queue drain: {elapsed:.1f}s")
    if failures:
        print(f"Errors: {len(failures)}; first error: {failures[0]}")
    if not all_detected or not target_met:
        raise SystemExit(
            "SOAK TEST FAILED: target pace was missed, backlog exceeded worker concurrency, "
            "or a call failed its expected safety check"
        )
    print("SOAK TEST PASSED: target rate sustained and every call completed with its expected finding")


if __name__ == "__main__":
    main()
