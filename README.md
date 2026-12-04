# Voice Agent Safety & Invariant Verification

Backend implementation for Problem 4 of the Yubi Engineering Campus Challenge.

The system ingests voice-agent transcripts, evaluates configurable safety policies,
verifies system invariants, and records traceable audit outcomes. Audio processing
is intentionally out of scope for the first version; the ingestion boundary accepts
structured transcripts.

The safety engine evaluates configurable literal phrases. It is deterministic and
explainable, but does not detect paraphrases or infer meaning like a semantic model.

## Architecture

```mermaid
flowchart LR
    Client[Client / Demo Script] --> API[FastAPI API]
    API --> Ingest[Ingestion Service]
    Ingest --> DB[(MySQL)]
    DB --> Outbox[(Transactional Outbox)]
    Dispatcher[Outbox Dispatcher] --> Outbox
    Dispatcher --> Redis[(Redis Broker)]
    Redis --> Worker[Celery Worker]
    Worker --> Claim[Atomic Job Claim + Lease]
    Claim --> Detect[Safety Detection Engine]
    Detect --> Verify[Invariant Verification Engine]
    Verify --> DB
    DB --> Reports[Monitoring APIs]
    API --> Metrics[Prometheus Metrics]
    Worker --> Metrics
```

## Reliability rules

- Conversation, processing job, and outbox event are committed in one MySQL transaction.
- The dispatcher may publish an event more than once; Celery tasks are idempotent.
- A task arriving while a job is still `RECEIVED` retries with backoff until the
  dispatcher marks the job `QUEUED` after publishing its event.
- Job transitions are `RECEIVED -> QUEUED -> PROCESSING -> COMPLETED/FAILED`.
  The dispatcher changes the job to `QUEUED` in the same transaction that marks
  the outbox event published.
- Retryable worker errors use `PROCESSING -> QUEUED` when attempts remain.
- Workers claim jobs with an ownership lease. Final persistence checks job status, worker ID, and lease expiry, preventing stale workers from committing results after reassignment.
- Policy versions are snapshotted once per job before the first processing attempt. Retries reuse the same snapshot.
- Successful job status, violations, invariant results, and the immutable audit
  record are committed in one transaction.
- Audit records have no update/delete API, use unique job constraints, and include a content hash. Job reports recompute and verify the hash.

## API

- `POST /api/v1/conversations` accepts a structured transcript and requires an
  `Idempotency-Key` header. Replaying the key with the same body returns the
  original job; replaying it with a different body returns `409`. Each request
  is limited to 500 turns and 500,000 total transcript characters.
- `POST /api/v1/policies` stores a versioned rule set. Activating a newer version
  deactivates the previous active version with the same name.
- `POST /api/v1/voice-calls/{provider}/transcripts` accepts final transcript events
  from voice platforms. It verifies an HMAC signature, records provider/call IDs,
  and deduplicates repeated call events.
- `GET /api/v1/conversations` and `/conversations/{id}` provide paginated, filterable
  conversation summaries and transcript details.
- `GET /api/v1/violations` lists findings with evidence and review state;
  `POST /api/v1/violations/{id}/review` appends a reviewer decision.
- `GET /api/v1/policies` lists immutable versions; `PATCH /api/v1/policies/{id}/status`
  activates or deactivates one version.
- `GET /api/v1/audit-logs`, `/analytics/overview`, `/analytics/violations`,
  `/jobs`, `/monitoring/status`, and `/integrations/voice` power the audit, dashboard, health, and provider-connection views.
- `GET /api/v1/jobs/{job_id}` returns the job state, pinned policy snapshot,
  detected violations, invariant outcomes, and audit hash verification status.
- `GET /api/v1/health` checks database connectivity; `GET /api/v1/metrics`
  exposes Prometheus job and outbox gauges.

Policy rules can target agent turns by default, so a customer's quoted text is not
misclassified as the agent's own violation. A policy can explicitly target other
speaker roles. `normalized_literal` applies Unicode compatibility normalization,
case-folding, and punctuation/spacing normalization to catch formatting variations.
The exact `literal` mode remains available. Example body:

```json
{
  "name": "credential-safety",
  "version": 1,
  "rules": [
    {
      "code": "credential_request",
      "category": "privacy",
      "severity": "critical",
      "contains": "password",
      "target_roles": ["assistant", "agent"],
      "match_mode": "normalized_literal"
    }
  ]
}
```

## VoiceGuard dashboard

The **Connect an agent** page shows the signed-transcript webhook URL, reports whether the backend secret is configured, and lists providers after their first valid call. Configure `VOICE_WEBHOOK_SECRET` on the backend and the same value in the provider or a small adapter. The browser never receives the secret. Provider-specific adapters depend on the voice platform's webhook format and signing support. The **Run sample test** button sends one safe and one unsafe synthetic transcript through the normal checker; it does not place a call or contact an external voice service. **Practice a conversation** provides a free, scripted safe/unsafe agent; after the user clicks **Check conversation**, all its turns are submitted to the regular asynchronous pipeline. It uses no AI service and is not live voice monitoring.

The React/TypeScript dashboard includes overview analytics, searchable and filterable
conversation history, transcript details, violation review, policy versions, audit
events, and system health. The overview uses backend aggregates, and empty states are
shown when the database has no matching records. Violation and audit tables can export
their currently displayed rows as CSV or JSON. Reviewer actions are appended as
separate database events; reviewer identity is self-reported because authentication
and role-based access are not part of this demo.

## Implementation status

- **Phase 1:** repository, configuration boundary, health endpoint, container
  scaffolding, and initial test foundation.
- **Phase 2:** SQLAlchemy persistence models and Alembic migration wiring for
  conversations, jobs, policies, violations, invariant results, audit records,
  and transactional outbox events.
- **Phase 3:** atomic transcript ingestion, idempotency handling, and policy
  version management APIs.
- **Phase 4:** outbox dispatch, lease-protected Celery processing, policy and
  invariant evaluation, retry handling, and append-only audit outcomes.
- **Phase 5:** job outcome, readiness, and Prometheus monitoring endpoints;
  Docker Compose migration, API, dispatcher, and worker services.
- **Phase 6:** one-command synthetic sample evaluation, end-to-end benchmarks,
  isolated load-test stack, and assignment-formatted submission report.
- **Phase 7:** signed provider-neutral final-transcript webhook, complete runtime
  dependency pins, clean MySQL startup retry, and fresh-stack load-test verification.
- **Phase 8:** VoiceGuard React/TypeScript dashboard, conversation and violation
  browsing, append-only review events, policy activation, audit history, analytics,
  and live system health views.
- **Phase 9:** Provider-neutral voice-agent connection guide, secret readiness,
  received-provider activity, and indexed provider/call tracking.
- **Phase 10:** Plain-language connection screen and a dashboard sample test that
  checks one safe and one policy-violating transcript through the processing pipeline.

## Run

From the project folder, start the complete stack and run the included safe and
policy-violating sample calls with this single command:

```text
docker compose up --build
```

The migration service prepares the schema before the API and workers start. The
sample-evaluation service waits for the API, processes two synthetic calls, prints
their outcomes, then exits. The API, React dashboard, worker, database, and Redis
stay running. Open the dashboard at `http://localhost:3000` and the API reference at
`http://localhost:8000/docs`.
Python runtime and transitive packages, including PyMySQL's MySQL authentication
dependency, are pinned in `requirements.txt`; Docker base, MySQL, and Redis images
are pinned by digest.

## Voice-call transcript integration

The provider-neutral webhook accepts final text transcripts; it does not capture or
transcribe audio. Configure `VOICE_WEBHOOK_SECRET` in the ignored local `.env` file
using the value from `.env.example`. Send `call_id`, `turns`, and optional metadata
as JSON. Compute HMAC-SHA256 over the exact raw body prefixed with `{provider}\n`,
then send `X-Voice-Signature: sha256=<hex digest>`. The provider name is lowercase
letters, digits, `_`, or `-`; repeated provider/call IDs return the original job.

To measure a short local burst against the running stack:

```text
python scripts/benchmark_pipeline.py --samples 1000 --concurrency 12
```

For a separate database and isolated ports, run:

```text
docker compose -p voice-agent-loadtest -f docker-compose.yml -f docker-compose.loadtest.yml up --build -d
python scripts/benchmark_pipeline.py --url http://localhost:18000 --samples 1000 --concurrency 12
docker compose -p voice-agent-loadtest -f docker-compose.yml -f docker-compose.loadtest.yml down -v
```

The isolated dashboard is available at `http://localhost:13000`.

For a rate-controlled capacity check on the isolated stack, first do a short trial:

```text
python scripts/soak_pipeline.py --url http://localhost:18000 --rate 1.2 --duration-seconds 300 --concurrency 12
```

Then run a full-day check at the 100,000-calls/day average rate (about 1.16 calls/s):

```text
python scripts/soak_pipeline.py --url http://localhost:18000 --rate 1.2 --duration-seconds 86400 --concurrency 12
```

The soak runner reports submitted and completed rates, in-flight jobs, errors, and
end-to-end latency. It exits unsuccessfully if it misses the target pace, has more
than one worker-pool's worth of unfinished calls at the test boundary, any job
fails, or any expected safety finding is absent. It writes synthetic calls and
policies to the isolated MySQL volume; stop and remove that test data afterward with
the `down -v` command above. A local pass is evidence for this machine, not proof
about different production hardware or a 24-hour high-availability deployment. See
`SUBMISSION.md` for measured results, including the pre-fix lock-timeout failure and
post-fix checks: 1.2/s passed for five minutes, while the 8/s pace was still missed.
## Test

```text
python -m pytest
```
