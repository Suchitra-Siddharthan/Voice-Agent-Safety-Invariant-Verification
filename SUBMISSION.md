# Problem 4 - AI Voice Agent Safety & Invariant Verification

Candidate Name: Suchitra S

Institution & Roll Identifier: College of Engineering, Guindy, Anna University | 2023103590

GitHub Repository Link: https://github.com/Suchitra-Siddharthan/Voice-Agent-Safety-Invariant-Verification

Target Commit Hash: 4056ca40301bda5b1130223af804ea8c4cb1e699

## 1. Problem Definition

Continuously inspect AI voice-agent calls for configurable policy violations and processing failures at a stated scale of 100,000 calls per day. This implementation accepts final transcripts; audio capture and speech recognition are outside scope.

The asynchronous API, transactional outbox, and worker architecture is designed for the 100,000-calls/day target (about 1.16 calls/second on average); sustained capacity at that scale has not been verified.

## 2. Solution Approach with Use Case

1. An operator creates a versioned policy.
2. A voice platform submits a call transcript to a provider-neutral HMAC-SHA256-signed webhook.
3. The API validates and deduplicates the call, then atomically stores its transcript, job, and outbox event.
4. Redis and Celery deliver work to workers, which pin policy versions, detect violations, verify invariants, and write an audit result.
5. The caller or dashboard retrieves processing status and findings.

Asynchronous processing adds queue latency but isolates ingestion from analysis and allows durable retries.

## 3. User Interface Design

The React dashboard shows call volume, searchable conversations and transcripts, violations and review actions, policy versions, audit history, and system health. Its connection screen runs a safe/unsafe sample check, offers a free scripted safe/unsafe conversation sent through the normal checker on request, and explains real-agent setup. The scripted demo is not a live AI or voice service. Sidebar status polls database, Redis, and worker health; its violation badge counts open findings. FastAPI OpenAPI remains available for API exploration.

## 4. System Architecture & Technical Approach

React/TypeScript and Nginx provide the dashboard. FastAPI validates transcript and webhook requests. SQLAlchemy and Alembic store data in MySQL; Redis brokers Celery jobs. The transactional outbox closes the database-to-queue delivery gap. A worker lease protects ownership of processing. Policies are configurable, versioned literal rules; normalized matching handles case, Unicode compatibility, and punctuation/spacing variation. Detection cost grows with transcript characters and configured rules. A canonical JSON SHA-256 hash supports audit-payload integrity checks. Python dependencies and container images are pinned; npm ci uses the committed lockfile.

## 5. Invariants, Concurrency & Edge Conditions

- Same idempotency key and body returns the original job; a changed body is rejected.
- Transcript, job, and outbox event commit atomically.
- Duplicate delivery is safe; only the current worker with a valid lease can commit.
- Retries reuse their original policy snapshot. Findings, invariant outcomes, and audit record commit together.
- Tests cover malformed requests, duplicate submissions, policy versioning, migration, outbox retries, worker leases, quoted user text, Unicode/format variations, audit tampering, webhook signatures/replays, and dashboard APIs.

Detection is literal, not semantic; paraphrases may be missed. Reviewer/admin actions are unauthenticated in this demo, reviewer names are self-reported, and real transcript retention/privacy controls are not included.

## 6. Empirical Benchmarks & Performance Metrics

On 2026-12-03, 1,000 synthetic calls at concurrency 12 completed with 1,000/1,000 expected findings: 10.51 calls/s, p50 1.12 s, p95 1.31 s.

On 2026-12-04, a pre-fix soak targeting 8/s ended at 90,793 submitted, 90,788 completed, 90,788/90,793 expected findings, and five HTTP 500 errors. It ran 12,500.7 s including drain; API logs showed MySQL lock-wait timeout 1205. Actual rate was 7.263/s; the run missed its target.

After changing the MySQL outbox dispatcher to READ COMMITTED, a five-minute 8/s check completed and detected all 2,203/2,203 calls with zero errors, but achieved 7.343 submitted/s and 7.317 completed/s, missing the target. At 1.2/s, a five-minute check passed: 360/360 calls, all expected findings, zero errors; p95 1.27 s. Short runs do not prove 100,000 calls/day sustained or 100,000 total calls; no 24-hour run was performed.

Environment: Windows, Acer Aspire Lite AL15-41 (Ryzen 5 5500U, 15.3 GB RAM), Docker Desktop 29.10.1/WSL2 (12 CPUs, about 7.98 GB), Python 3.12, MySQL 8.0.40, Redis 7.4.1. Synthetic two-turn transcripts; sustained production capacity and 24-hour operation remain unverified.

## 7. Trade-Off Analysis & Scalability Limits

The 1,000-call burst exceeded the 1.16 calls/s daily average but was not sustained. The initial soak exposed database lock contention; the dispatcher isolation change removed errors in the short post-fix checks, though 8/s still exceeded the measured pace. Other likely bottlenecks are transcript JSON I/O and serial outbox polling. Production deployment also needs authenticated roles and privacy controls.

## 8. AI Assistance Audit Log

OpenAI ChatGPT and Codex desktop (GPT-6 family) assisted with implementation and review. An invariant test exposed a field-name mismatch (`name` versus `invariant_name`) in persistence; the mapping was corrected. Adversarial tests showed quoted user text could be falsely flagged as agent speech; role-aware matching fixed it. Docker startup exposed incompatible Celery/Redis client versions; pinned dependency changes resolved the mismatch. The backend suite passed 28 tests; the frontend production build and fresh database migration succeeded.
