# Engineering Spec Quality Checklist: Channel Operations for Org-Scoped Common Users

**Purpose**: Validate the engineering spec before planning or implementation
**Created**: 2026-12-11
**Feature**: [spec.md](../spec.md)

## Origin

- [x] Product Spec is `none`, and the origin section matches the format required by the constitution, field for field
- [x] Problem and acceptance criteria are concrete and observable
- [x] Every acceptance criterion maps to a test in this repository (see Test Strategy T01-T17)

## Technical Completeness

- [x] Scope in this repository is bounded, and what other repos own is named (flows: RapidPro roles and `has_org_perm`)
- [x] Current state references real paths in this codebase (`weni/internal/channel/views.py:38-42`, `weni/internal/views.py:11`, `weni/internal/channel/tests.py:23`, and others)
- [x] Technical approach names the components affected and the flow between them
- [x] Every changed public interface appears in Contracts with its SemVer impact
- [x] Backward compatibility is stated for each change; the one change for internal callers (404 body on missing channels) is called out
- [x] Data model and migration reversibility are covered: the feature persists nothing
- [x] Peak load is declared as a peak, with its window: 10 requests per 24 h (Non-Functional Requirements). The source is still to be attached (A7).
- [x] Observability states what is logged, with which context, and which correlation identifier
- [x] Failure handling states timeouts, retriable failures, bounds and idempotency (no external calls; `destroy` non-atomicity recorded as follow-up)
- [x] The trust boundary and the server-side authorization check are identified

## Verifiability

- [x] Every success or acceptance criterion maps to a test in this repository
- [x] Flow coverage covers complete use cases through the URL routes, not only isolated methods
- [x] Failure paths are covered, not only the success path (T04, T05, T07, T08, T14, T16)
- [x] Rollout and rollback are described, and rollback is safe

## Constitution

- [x] Every principle this feature touches has a row in Constitution Alignment
- [x] Every departure from a MUST is justified in the spec, not left to the code (Constitution IV base-class `IsAuthenticated`; Constitution VII unpaginated `list`)
- [x] No obligation of the constitution is left as an unfilled placeholder. Peak load (Constitution VII) is declared; Q1 is resolved (D-11).

## Open Clarifications

- [x] Q1 answered: Customer Support innate `channels.channel_read` scope, option A (retrieve across orgs), recorded as D-11
- [x] Q2 answered: peak load of `ChannelEndpoint` declared as 10 requests per 24 h (current internal callers); source still to be attached (A7)

## Notes

- Items marked incomplete require spec updates before `/speckit-plan` or `/speckit-implement`.
- Iteration 3 result: all items pass. Q1 is resolved (D-11) and Q2 is declared (10 requests per 24 h). Open follow-ups, not blockers for the checklist: attach the source of the peak figure before merge (A7), and confirm Assumptions A1 and A3 against the cited flows commit.
