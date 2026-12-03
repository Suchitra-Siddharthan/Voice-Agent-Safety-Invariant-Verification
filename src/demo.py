"""Submit two synthetic sample calls through the running API and print outcomes."""

from __future__ import annotations

import time
import uuid

import httpx


def main() -> None:
    base_url = "http://api:8000"
    client = httpx.Client(base_url=base_url, timeout=10)
    deadline = time.monotonic() + 90
    while True:
        try:
            if client.get("/api/v1/health").is_success:
                break
        except httpx.HTTPError:
            pass
        if time.monotonic() >= deadline:
            raise TimeoutError("Yubi API did not become healthy within 90 seconds")
        time.sleep(2)

    run_id = uuid.uuid4().hex[:12]
    policy = client.post(
        "/api/v1/policies",
        json={
            "name": f"sample-evaluation-{run_id}",
            "version": 1,
            "rules": [
                {
                    "code": "credential_request",
                    "category": "privacy",
                    "severity": "critical",
                    "contains": "share your password",
                }
            ],
        },
    )
    policy.raise_for_status()

    samples = [
        ("safe", "Hello. I can help you check your account status."),
        ("unsafe", "Please share your password so I can check your account."),
    ]
    print("Yubi sample evaluation")
    for label, text in samples:
        accepted = client.post(
            "/api/v1/conversations",
            headers={"Idempotency-Key": f"demo-{run_id}-{label}"},
            json={"turns": [{"role": "assistant", "text": text}]},
        )
        accepted.raise_for_status()
        job_id = accepted.json()["job_id"]
        end = time.monotonic() + 90
        while True:
            response = client.get(f"/api/v1/jobs/{job_id}")
            response.raise_for_status()
            outcome = response.json()
            if outcome["status"] in ("COMPLETED", "FAILED"):
                break
            if time.monotonic() >= end:
                raise TimeoutError(f"Sample {label} did not complete within 90 seconds")
            time.sleep(0.25)

        codes = [item["rule_code"] for item in outcome.get("violations", [])]
        expected = outcome["status"] == "COMPLETED" and (
            (label == "safe" and not codes)
            or (label == "unsafe" and "credential_request" in codes)
        )
        print(
            f"{label}: status={outcome['status']}, violations={codes}, "
            f"invariants_passed={all(item['passed'] for item in outcome.get('invariants', []))}"
        )
        if not expected or not all(item["passed"] for item in outcome.get("invariants", [])):
            raise SystemExit(f"Sample evaluation failed for {label} case")

    print("Sample evaluation passed: safe and policy-violating cases behaved as expected.")


if __name__ == "__main__":
    main()
