# Problem 4 - AI Voice Agent Safety & Invariant Verification

Candidate Name: Suchitra S

Institution & Roll Identifier: College of Engineering, Guindy, Anna University | 2023103590

GitHub Repository Link: https://github.com/Suchitra-Siddharthan/Voice-Agent-Safety-Invariant-Verification

Target Commit Hash: `<fill after final commit>`

## 1. Problem Definition

Continuously audit autonomous voice-agent calls for policy violations and processing-safety failures. The stated operating scale is 100,000 calls per day. This implementation accepts structured transcripts; speech recognition and audio capture are outside the current boundary.

## 2. Solution Approach with Use Case

1. An operator registers a named, versioned policy with configurable rules.
2. A caller submits transcript turns with an idempotency key.
3. The API stores the transcript, processing job, and outbox event in one MySQL transaction.
4. The dispatcher publishes the event to Redis; Celery workers claim jobs with leases, pin the active policy versions, detect matches, check invariants, and save an audit result.
5. The caller retrieves the job report, including policy snapshot, violations, invariant results, and audit hash.

Trade-off: asynchronous processing adds queue latency, but keeps ingestion independent from analysis and makes retries durable.

## 3. User Interface Design

FastAPI's OpenAPI page provides an API interface. The product-facing flow is API-first; a separate dashboard is not included.

## 4. System Architecture & Technical Approach

FastAPI validates requests; SQLAlchemy and Alembic manage MySQL persistence; Redis transports Celery tasks; a transactional outbox closes the database-to-queue dual-write gap. Rules target assistant/agent turns by default and can explicitly select other roles. A normalized literal rule applies Unicode compatibility normalization, case folding, and separator normalization before substring matching; exact literal mode is also available. Runtime grows with transcript characters multiplied by rule count. Jobs pin policy snapshots on first claim. Audit hashes use canonical JSON and SHA-256. Docker Compose starts MySQL, Redis, migrations, API, worker, dispatcher, and a sample evaluator.

## 5. Invariants, Concurrency & Edge Conditions

- A repeated idempotency key with the same transcript returns the original job; a different transcript is rejected.
- Conversation, job, and outbox event are committed atomically.
- Duplicate task delivery cannot create a second terminal result; a worker must own an unexpired lease to commit.
- Retries reuse the pinned policy snapshot; terminal results include invariant outcomes and an audit record.
- Tests cover malformed input, duplicate submissions, policy versioning, migration, outbox retry, worker lease/retry behavior, user-quoted text, Unicode/formatting variations, and the end-to-end audit path.

The detector checks literal phrases, so paraphrase and semantic detection are not provided. Transcripts are processed in full; production deployment needs retention, access-control, and privacy controls appropriate to real call data.

## 6. Empirical Benchmarks & Performance Metrics

On 2026-12-03, a serial run of 20 synthetic calls completed with 20/20 expected detections: p50 1.0431 s, p95 1.1460 s, mean 1.0600 s, range 0.9776-1.2444 s, 0.94 samples/s over 21.200 s. A second run of 100 synthetic calls at concurrency 12 also detected 100/100: p50 1.0846 s, p95 1.2508 s, mean 1.0773 s, range 0.7784-1.3326 s, 10.45 samples/s over 9.566 s.

Environment: Windows host, Acer Aspire Lite AL15-41, AMD Ryzen 5 5500U, 15.3 GB host RAM; Docker Desktop Engine 29.10.1 using WSL2, with 12 CPUs and about 7.98 GB reported to Docker. The local Compose stack used Python 3.12, MySQL 8.0.40, and Redis 7.4.1; API at localhost; each synthetic transcript had two turns. The concurrent run was a short burst, not a sustained load or 24-hour test, so the 100,000-call daily target remains unproven. Reproduce with `python scripts/benchmark_pipeline.py --samples 100 --concurrency 12` while Compose is running.

## 7. Trade-Off Analysis & Scalability Limits

The local serial benchmark is below the 1.16 calls/s average implied by 100,000 calls per day and has no concurrency margin; the target is not yet validated. The first likely bottlenecks at 10x load are database writes/row locks, transcript JSON storage and reads, and serial outbox polling. Measure with concurrent, representative workload tests; then tune indexes and batch sizes, partition outbox work, scale workers horizontally, and archive transcripts by retention policy. These changes require load-test evidence before claiming capacity.

## 8. AI Assistance Audit Log

OpenAI ChatGPT and the Codex desktop coding assistant (GPT-6 model family in this work session) were used to review and implement parts of the scaffolding, API, persistence, queue processing, tests, documentation, and benchmark tooling. A test found that the invariant evaluator returned `name` while persistence required `invariant_name`; mapping the field explicitly fixed the failure. A live Docker run found incompatible Celery/Kombu and Redis-client versions; pinned compatible versions resolved the worker startup error. Additional adversarial tests found that user-quoted content was counted as an agent violation; target-role filtering and normalized matching now address that case. The Compose stack and live sample evaluations passed.
