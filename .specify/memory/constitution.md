<!--
Sync Impact Report:
- Version change: none → 1.0.0
- Modified principles: initial generation from canonical engineering and backend constitutions
- Added sections: Core Principles (I–XVII), Technical Stack and Repository Constraints, Governance
- Removed sections: template placeholders
- Follow-up TODOs: none

Provenance:
- Source: weni-ai/vtex-cx-engineering-constitutions (main)
- Domains: backend
-->

# RapidPro Apps (`weni-rp-apps`) Constitution

## Core Principles

### I. Version Control and Review
All code MUST enter the `main` branch through a pull request. A merge MUST require at least one approved review and a green CI run. Direct pushes to `main` MUST be blocked via platform branch protection. Pull requests MUST stay below 2,000 changed lines (additions plus deletions), excluding machine-generated artifacts (such as `poetry.lock` or generated protobuf stubs); larger changes MUST be split into smaller, reviewable pull requests (stacked or sequential), each leaving `main` in a working state.

**Rationale:** The policy is only real when enforced by the platform, not by trust. Peer review and a protected `main` branch keep history auditable and prevent unreviewed changes from reaching production. Keeping pull requests under 2,000 changed lines preserves human and automated review quality, avoids silent skips from diff-size limits, reduces merge conflicts, and makes regressions easier to isolate and revert.

### II. Security and Secrets
Secrets MUST never be committed to the repository. Secrets MUST be provided by an external secrets manager and injected at runtime (e.g. via environment variables loaded through `django-environ` in the host RapidPro instance). Access MUST follow least privilege by default. Dependencies declared in `pyproject.toml` and `poetry.lock` MUST come only from trusted sources and MUST be checked for known vulnerabilities.

**Rationale:** Leaked credentials and untrusted dependencies are among the most common and most damaging breaches; prevention is far cheaper than remediation.

### III. Never Trust the Client
Everything that reaches the server from outside — HTTP/DRF requests, gRPC calls, third-party webhooks, queue messages, or another service's API — MUST be treated as potentially malicious, incomplete, or incorrect until rigorously validated. Every external input MUST be validated for type, format, range, and business rules at the server boundary (e.g. DRF serializers or gRPC request validators) before use, and MUST NOT be interpolated directly into queries, commands, templates, file paths, or unvalidated outbound URLs. Inbound webhooks, callbacks, and tokens MUST be verified for authenticity, expiry, and replay protection before any side effect, using server-fixed algorithms and constant-time secret comparison. Authorization MUST be enforced on the server for every request, regardless of any check already performed by the client.

**Rationale:** Clients and external producers run outside the server's control and can be inspected, modified, replayed, or bypassed. Validating inputs, parameterizing queries and outbound targets, and verifying cryptographic authenticity before side effects prevent injection, SSRF, replay, and privilege-escalation attacks that client-side checks can never stop.

### IV. Explicit, Scoped Authorization
Every endpoint in `weni/` MUST declare an explicit permission that verifies the caller is allowed to perform that action on that specific resource — identity alone MUST NOT be treated as authorization. Access MUST be denied by default: an endpoint that declares no permission, or declares an empty one, MUST be rejected rather than left open. Endpoints MUST expose only the HTTP methods or actions required by their contract; unintended verbs on shared handlers or viewsets MUST be closed. In the rare case an endpoint must be reachable without an authenticated user, it MUST use a permission dedicated to that endpoint, named for the reason it is open and implementing the check that replaces user identity (such as a webhook signature or an internal token), and the justification MUST be recorded in the engineering spec.

Every read, write, and related-resource reference on a scoped entity (such as organization/project resources) MUST enforce the caller's scope boundary in the data access layer; an omitted or empty filter MUST NOT widen a query across scopes, and server-owned ownership or role fields MUST NOT be writable from external input. Background workers and Celery tasks (e.g. under `weni/internal/tasks.py` and `weni/internal/msgs/tasks.py`) MUST re-verify scope and current state rather than trusting message payloads blindly.

In Django REST Framework, `IsAuthenticated` and `AllowAny` MUST NOT be used under any circumstance: not in `permission_classes`, not in the `@permission_classes` decorator, not in `DEFAULT_PERMISSION_CLASSES`, not composed with other permissions through `&` or `|`, and not as a base class. A custom permission whose check unconditionally grants access is equivalent to `AllowAny` and is equally forbidden. `DEFAULT_PERMISSION_CLASSES` MUST be set explicitly in the host RapidPro configuration, because when it is omitted the framework falls back to `AllowAny`.

**Rationale:** `IsAuthenticated` only proves that a caller has a valid session, not that they may touch a given project or record, so it silently opens every resource to any logged-in user of any tenant. `AllowAny` removes the check entirely, and it is also what DRF applies when no default is configured, so an omission becomes a public endpoint. Forbidding both by name makes the rule mechanically checkable in review and CI, and forcing open endpoints through a dedicated, named permission keeps every exception visible and tied to the check that justifies it. Enforcing closed verbs, data-layer scope predicates, related-record ownership checks, and worker re-verification ensures tenant isolation holds across every entry point, not only at the route decorator.

### V. Fail Gracefully and Predictably
Every external dependency will eventually fail: networks fluctuate, databases reach connection limits, and third-party APIs or internal services go down without warning. Calls to external dependencies MUST have explicit timeouts and MUST NOT block indefinitely. Multi-step writes that must succeed or fail together MUST run atomically (e.g. `django.db.transaction.atomic`) so a partial failure cannot leave persisted state inconsistent or trigger premature external side effects. Failures MUST be handled explicitly and surfaced as consistent, well-defined error responses — never as unhandled crashes or leaked internal details.

**Rationale:** Failure is a certainty, not an edge case. Timeouts, atomic writes, and predictable error boundaries keep partial outages contained and observable instead of letting a failing dependency corrupt state, take down the system, or expose internals to callers.

### VI. Bounded Retry Over REST
When data is propagated between services over a REST call, a failure in that call MUST be retried rather than dropped. A retry MUST be attempted only when the failure could plausibly succeed on another attempt — a connection error, a request timeout, an HTTP 5xx, or an HTTP 429 — and MUST NOT be attempted on a 4xx that reflects a defect in the request itself. A retry MUST only be applied to an operation that is idempotent or protected by a deduplication key; when the operation is neither, it MUST be made idempotent rather than left without retry. Every retry policy MUST define a maximum number of attempts and a backoff strategy; unbounded retry MUST NOT be used. When the attempts are exhausted, the failure MUST be logged and MUST remain recoverable — it MUST NOT be silently discarded.

**Rationale:** Propagation between services fails for transient reasons far more often than for permanent ones, so retrying keeps services converging instead of drifting apart. Retrying only retryable errors on idempotent operations with bounded attempts and backoff prevents amplifying load on degraded dependencies, while logging and keeping exhausted failures recoverable prevents silent data loss.

### VII. Scalability and Peak Load
Every service and app component MUST be stateless so that the host RapidPro deployment can scale horizontally: state that outlives a single request MUST NOT be kept in process memory or on local disk, and MUST live in an external store shared by all instances. The peak load a service or endpoint is expected to sustain MUST be declared in its engineering spec, stated as peak and not as average.

Collection queries and list endpoints MUST be bounded through pagination or explicit caps and indexed on hot scope and filter paths; N+1 query loops and spawning OS processes inside request handlers MUST NOT be introduced. Long-running bulk imports, synchronizations, or fan-out work SHOULD execute asynchronously and idempotently (e.g. via Celery tasks) rather than blocking request handling. Shared cache keys for scoped data MUST include the scope identifier (and actor identifier when actor-specific), define an explicit TTL, and be invalidated or versioned by every write path that mutates the underlying data.

**Rationale:** Capacity is a design input, not something to be discovered during an incident. Statelessness enables horizontal scaling, declaring peak load turns scalability into a reviewable number, and bounded queries, background offloading, and scope-isolated caches prevent connection exhaustion, cross-tenant cache leaks, and stale state under peak traffic.

### VIII. Backward-Compatible Data Evolution
Django schema changes and data migrations (e.g. under `weni/*/migrations/`) MUST be committed with the code that requires them and MUST remain backward-compatible with the currently deployed RapidPro application version so a rollout can be safely rolled back without data loss or downtime. Destructive schema changes — such as dropping, renaming, or tightening a column still read or written by live instances — MUST follow an expand-and-contract sequence across separate deployments unless downtime is explicitly approved in the engineering spec.

**Rationale:** Application instances and database migrations rarely switch atomically during deploys or rollbacks. Keeping every schema step compatible with the previous running version ensures a bad release can be reverted immediately without breaking production traffic.

### IX. Observability and Diagnosable Errors
Logs MUST be structured and MUST never contain secrets or sensitive personal data. Errors MUST be traceable across components through correlation or trace identifiers. Errors MUST NOT be silently swallowed; caught failures MUST either be handled explicitly as part of expected control flow or recorded with structured context.

Every error reported to an error-tracking system (such as Elastic APM via `elastic-apm` or Sentry in the host instance) MUST carry enough context to be located and filtered without reproducing it: at minimum the project identifier, the account identifier, the user identifier, and the correlation identifier of the request. Those identifiers MUST be opaque. Sensitive personal data — names, e-mail addresses, phone numbers, or government identifiers — MUST NOT be attached to an error report under any circumstance.

**Rationale:** Structured, privacy-safe telemetry with opaque identifiers makes incidents diagnosable and filterable without creating data-exposure risks, while forbidding silent catch-all handlers prevents failures from disappearing without a trace.

### X. Code Clarity, Language, and Explicitness
All code, identifiers, comments, and technical documentation MUST be written in English; domain-specific terms or acronyms that only carry meaning in their original language MAY remain untranslated. Code MUST prioritize clarity over brevity or cleverness so that what happens is evident where it is written. Comments MUST explain *why* a non-obvious decision was made — the constraint, trade-off, or external quirk behind it — and MUST NOT restate *what* the code already expresses; code that needs a comment to explain what it does SHOULD be rewritten to say it directly. Dead branches and commented-out code MUST NOT be committed.

Hidden side effects and implicit control flow MUST NOT be introduced to save lines. Any literal that carries domain or operational meaning — a threshold, a limit, a timeout, a retry count — MUST be a named constant rather than an inline value; literals that carry no meaning beyond their own value, such as an index of `0` or an increment of `1`, are exempt.

**Rationale:** A shared language, self-explanatory code, explicit control flow, and named constants let any engineer across teams read, review, and maintain the repository without hidden context, whereas narrative comments, dead code, and unexplained magic numbers drift out of sync and obscure operational limits.

### XI. Proportional Design
Every change MUST use the simplest design that satisfies the current specification within the repository's established Django/DRF/gRPC architecture. Abstractions, indirection layers, extension points, or configuration flags MUST NOT be introduced for hypothetical future needs when only a single concrete use case exists, unless required by an architectural boundary of the project. Every decision encoded in code or configuration — a business rule, a shared default, an environment value — MUST have a single source of truth within the repository, whereas incidental duplication MAY remain local when extracting it would create premature coupling. Root causes MUST be fixed rather than masked with workarounds, and redundant checks SHOULD NOT repeat invariants already enforced by types, schemas, or an upstream boundary.

**Rationale:** Speculative abstractions, pass-through wrappers, and redundant defensive checks add cognitive and maintenance cost without solving a real problem today. Giving every encoded decision a single source of truth prevents behavioral and environment drift, while waiting for concrete use cases before abstracting keeps coupling low.

### XII. Contained Changes
A change MUST be limited to the context it was asked to address. Refactoring, renaming, reformatting, or behavior adjustments outside that context MUST NOT ride along; each belongs to its own change. This principle governs the scope of a change as a whole; the requirement that each commit be atomic governs how that change is divided internally, and a change that stays within scope MAY still span several commits.

**Rationale:** A change that reaches beyond its stated scope is a change nobody reviewed on purpose. It hides the intended fix inside unrelated edits, makes the diff expensive to read, and turns a revert into a choice between losing the fix and keeping an unrelated regression.

### XIII. Verification Integrity and Flow-Level Testing
Automated checks and tests MUST verify real behavior and MUST fail when the behavior, contract, or guard they cover regresses. A test MUST NOT mock, stub, or bypass the subject, permission, filter, or boundary contract it claims to prove. Automated test suites that run on every change MUST be deterministic and hermetic: external networks, third-party APIs, and shared infrastructure outside the test harness MUST be stubbed or isolated at the boundary rather than called live. Test suites that intentionally exercise real dependencies (integration, end-to-end, contract) MAY reach them when they are labeled as such, run in a dedicated stage separate from the per-change suite, and never target production resources. Failing checks, lint rules (`flake8`, `black`), type checks, or coverage gates MUST NOT be silenced or skipped without an explicit justification.

Every flow MUST have at least one test covering the complete use case through its real entry point, authorization, and persistence layer (executed via the host RapidPro test harness), from input to resulting effect. Tests that assert a single method in isolation are allowed and SHOULD be used to explore edge cases and input variations that are expensive to reach through the whole flow — but they MUST NOT be the only coverage a flow has. Every flow MUST cover its success path and its failure paths; whenever an operation is restricted by role or resource scope, flow tests MUST also cover refusal paths proving that unauthenticated, unauthorized, or cross-scope requests are rejected and leave persisted state unchanged.

**Rationale:** A green suite that mocks away the mechanism under test, tests only isolated methods while routing or permissions are broken, or disables quality gates creates false confidence where defects hide. Hermetic boundaries keep per-change tests fast and reproducible, while exercising real entry points across happy, error, and refusal paths proves both functional correctness and tenant isolation.

### XIV. Versioned Contracts and Changelog Maintenance
Any change to a public interface of `weni-rp-apps` (Python modules, Django apps, HTTP/DRF endpoints, gRPC contracts) MUST be versioned following SemVer. Changes MUST be backward compatible or ship with an announced deprecation path. Silent breaking changes MUST NOT be introduced.

Because `weni-rp-apps` is a published PyPI library consumed by `weni-ai/flows`, the repository MUST maintain `CHANGELOG.md` following Keep a Changelog format. Every user-facing change MUST appear in `CHANGELOG.md` under the appropriate category (`Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`), and version bumps in `pyproject.toml` and release tags MUST follow SemVer.

**Rationale:** Consumers depend on stable contracts; explicit versioning, deprecation paths, and a well-maintained changelog communicate impact clearly and give downstream services a predictable path to upgrade without outages.

### XV. Specification Traceability
An engineering spec either derives from a product spec or originates in engineering. Both are regular paths of the process; neither requires a justification, and either may follow the full or the lite cycle.

When the change has a product spec, the engineering spec MUST derive from exactly one approved product spec and MUST reference it through an immutable, pinned version (commit or tag) — a mutable URL or ID alone MUST NOT be used. The product spec MUST exist and be tagged before its engineering spec is created. An engineering spec MUST NOT redefine the "what" it inherits: problem, scope, success criteria, and binding decisions belong to the product spec. A technical architecture document SHOULD be produced for non-trivial features; when it exists it MUST be linked from the engineering spec, also pinned by commit/tag, but its absence MUST NOT block the engineering spec.

An engineering spec derived from a product spec MUST open with an inheritance section in exactly this format:

```markdown
## Inheritance from Product Spec
- Product Spec: <title> — <URL>
- Pinned version: <commit/tag>
- Architecture doc: <none | URL + commit/tag>
- Inherited binding decisions: <short list>
- Scope of this spec: <slice implemented by this repo>
- Divergences: <none | link to amendment>
```

An engineering spec without a product spec states its own "what" and MUST open with an origin section in exactly this format:

```markdown
## Origin Without Product Spec
- Product Spec: none
- Problem: <what is wrong or missing, in one or two sentences>
- Acceptance criteria: <observable outcomes that prove the change is done>
```

**Rationale:** Traceability from intent to technical execution keeps decisions auditable and lets any change be traced back to the need that justified it. Pinning product spec versions prevents divergent readings mid-flight, while enforcing a fixed opening format for both paths keeps the origin machine-checkable and uniform across every repository.

### XVI. No Silent Divergence
When a technical need contradicts something inherited from the product spec — scope, success criteria, or a binding decision — the divergence MUST NOT be implemented silently in code. It MUST be raised as an amendment in the product repository and recorded in the `Divergences` field of the engineering spec's inheritance section, linking to that amendment. Once the amendment is approved and produces a new tag, the engineering spec's `Pinned version` MUST be updated to it. A technical difference that contradicts nothing inherited is not a divergence but an implementation decision, and MUST live in the engineering spec. This principle applies only to engineering specs derived from a product spec; a spec without one inherits nothing it could diverge from.

**Rationale:** In a federated model where the product spec is the single source of truth, a silent code deviation makes intent and implementation drift apart with no audit trail. Forcing divergences through amendments keeps the spec authoritative and every decision traceable back to an agreed change.

### XVII. Commit Messages
Commits MUST follow Conventional Commits format: `<type>: <description>`. Allowed types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`. The description MUST be imperative, specific, and no longer than 50 characters. Commits MUST be atomic: one logical change per commit.

**Rationale:** Conventional commits enable automated changelog generation and semantic versioning. Atomic commits simplify bisecting, reverting, and reviewing.

## Technical Stack and Repository Constraints

- **Package & Runtime:** `weni-rp-apps` is a Python (`>=3.10,<3.13`) package managed with Poetry (`pyproject.toml`, `poetry.lock`) and distributed via PyPI (`.github/workflows/build-rapidpro-apps-pypi.yaml`).
- **Host Integration:** This repository is not a standalone Django project (there is no `manage.py`). All Django apps live under `weni/` (e.g. `weni/internal/`, `weni/orgs_api/`, `weni/s3/`, `weni/success_orgs/`, `weni/template_message/`, `weni/ticketer_queues/`) and are installed into a host RapidPro (`weni-ai/flows`) Django instance.
- **Formatting & Linting:** Code MUST conform to `black` (`--line-length=119`) and `flake8` (`.flake8`), enforced locally via `.pre-commit-config.yaml` (`check-merge-conflict`, `end-of-file-fixer`, `black`, `flake8`).
- **API & Transport Frameworks:** HTTP APIs use Django REST Framework (`drf-nested-routers`), and RPC services use `djangogrpcframework`, `grpcio`, and `protobuf`.

## Governance

This constitution supersedes all other repository-local practices. Amendments MUST be documented via pull request with an updated Sync Impact Report, rationale, and migration plan when existing code is affected.

- **Versioning Policy:** Governance versions follow SemVer (`MAJOR.MINOR.PATCH`):
  - `MAJOR`: backward-incompatible removal or redefinition of a core principle.
  - `MINOR`: addition of a new principle or section, or material expansion of guidance.
  - `PATCH`: clarifications, wording refinements, or non-semantic fixes.
- **Compliance & Review:** All pull requests, code reviews, and implementation plans MUST verify compliance through a Constitution Check. In Speckit workflows, `/speckit.analyze` treats any conflict with a `MUST` rule in this constitution as `CRITICAL`. Any complexity or exception MUST be explicitly justified in the engineering spec and reviewed.

**Version**: 1.0.0 | **Ratified**: 2026-12-11 | **Last Amended**: 2026-12-11
