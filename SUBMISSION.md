# Problem 4 - AI Voice Agent Safety & Invariant Verification

Candidate Name: Suchitra S

Institution & Roll Identifier: College of Engineering, Guindy, Anna University | 2023103590

GitHub Repository Link: https://github.com/Suchitra-Siddharthan/Voice-Agent-Safety-Invariant-Verification

Target Commit Hash: 2c30b15a74882c7c45d915cbea09ce816d919656

## 1. Problem Definition

Continuously audit autonomous voice-agent calls for policy violations and processing-safety failures. The stated operating scale is 100,000 calls per day. A signed provider-neutral webhook accepts final transcripts; audio capture and speech recognition are not included.

## 2. Solution Approach with Use Case

1. An operator registers a named, versioned policy with configurable rules.
2. A voice platform sends a call ID and final transcript signed with HMAC-SHA256.
3. The API verifies the signature, deduplicates provider/call ID, then atomically stores the transcript, job, and outbox event.
4. The dispatcher publishes the event to Redis; Celery workers claim jobs with leases, pin the active policy versions, detect matches, check invariants, and save an audit result.
5. The caller retrieves the job report, including policy snapshot, violations, invariant results, and audit hash.

Trade-off: asynchronous processing adds queue latency, but keeps ingestion independent from analysis and makes retries durable.

## 3. User Interface Design

The VoiceGuard React dashboard provides overview charts, searchable conversations, transcript details, violation review, policy management, audit history, and system monitoring. FastAPI's OpenAPI page remains available for API exploration.

## 4. System Architecture & Technical Approach

React/TypeScript serves the VoiceGuard dashboard through Nginx and calls FastAPI endpoints for analytics, conversations, violations, policies, audit events, and monitoring. FastAPI validates requests and HMAC-signed provider events; SQLAlchemy/Alembic persist to MySQL; Redis/Celery process jobs. A transactional outbox prevents lost queue events. Rules default to assistant/agent turns, can target other speakers, and support exact or normalized literal matching (Unicode, case, and separator normalization). Detection scales with transcript characters multiplied by the number of rules. Jobs pin policies on first claim. Reports recompute canonical JSON SHA-256 hashes and flag mismatches; hashes detect payload edits only while the stored hash remains unchanged. Docker Compose runs the complete local stack and sample evaluator.

## 5. Invariants, Concurrency & Edge Conditions

- A repeated idempotency key with the same transcript returns the original job; a different transcript is rejected.
- Conversation, job, and outbox event are committed atomically.
- Duplicate task delivery cannot create a second terminal result; a worker must own an unexpired lease to commit.
- Retries reuse the pinned policy snapshot; terminal results include invariant outcomes and an audit record.
- Tests cover malformed input, duplicate submissions, policy versioning, migration, outbox retry, worker lease/retry behavior, user-quoted text, Unicode/formatting variations, tampered audit payloads, and the end-to-end audit path.

The detector checks literal phrases, so paraphrase and semantic detection are not provided. Transcripts are processed in full; production deployment needs retention, access-control, and privacy controls appropriate to real call data. Dashboard administration and reviewer actions are not authenticated; reviewer names are self-reported in this demo.

## 6. Empirical Benchmarks & Performance Metrics

On 2026-12-03, a serial run of 20 synthetic calls completed with 20/20 expected detections: p50 1.0431 s, p95 1.1460 s, mean 1.0600 s, range 0.9776-1.2444 s, 0.94 samples/s over 21.200 s. A second run of 100 calls at concurrency 12 detected 100/100: p50 1.0846 s, p95 1.2508 s, mean 1.0773 s, range 0.7784-1.3326 s, 10.45 samples/s over 9.566 s. A fresh isolated Compose stack then processed 1,000 calls at concurrency 12 with 1,000/1,000 expected detections: p50 1.1298 s, p95 1.4612 s, mean 1.1555 s, range 0.6188-3.3999 s, 10.33 samples/s over 96.798 s. A new rate-controlled soak runner completed a 30-second check at 1.2 calls/s with 36/36 expected detections; p50 0.7144 s and p95 1.2194 s. The 24-hour soak has not yet been run.

Environment: Windows host, Acer Aspire Lite AL15-41, AMD Ryzen 5 5500U, 15.3 GB host RAM; Docker Desktop Engine 29.10.1 using WSL2, with 12 CPUs and about 7.98 GB reported to Docker. The local Compose stack used Python 3.12, MySQL 8.0.40, and Redis 7.4.1; API at localhost; each synthetic transcript had two turns. The concurrent run was a short burst, not a sustained load or 24-hour test, so 100,000 calls/day remains unproven.

## 7. Trade-Off Analysis & Scalability Limits

Serial throughput is below the 1.16 calls/s daily average; the 1,000-call synthetic burst reaches 10.33 calls/s but does not validate sustained capacity. Likely 10x bottlenecks are database writes/locks, transcript JSON I/O, and serial outbox polling. Measure representative sustained load, then tune indexes/batches, partition outbox work, scale workers, and archive transcripts by retention policy.

## 8. AI Assistance Audit Log

OpenAI ChatGPT and Codex desktop (GPT-6 family in this session) assisted with implementation, tests, documentation, and benchmarks. A test exposed an invariant field mismatch (`name` vs. `invariant_name`), fixed in persistence mapping. Docker revealed incompatible Celery/Kombu and Redis-client versions; pinned versions fixed startup. A clean MySQL start exposed the need for PyMySQL's cryptography authentication dependency; it is now pinned and verified with a fresh migration. Adversarial tests exposed user-quoted text being reported as an agent violation; target-role filtering and normalized matching fixed this. Signed-webhook tests cover missing secrets, body tampering, and replay deduplication. The rate-controlled runner was validated at the target average for 30 seconds. The full backend suite passed all 26 tests, including dashboard API coverage. The frontend production build succeeded, and npm audit reported zero production dependency vulnerabilities. Fresh MySQL migration and sample evaluation succeeded.

