# Implementation Plan: Channel Operations for Org-Scoped Common Users

**Branch**: `001-channel-org-permissions` | **Date**: 2026-12-11 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-channel-org-permissions/spec.md`

## Summary

Open all seven `ChannelEndpoint` actions (`create`, `create_wac`, `list`, `retrieve`, `update`, `partial_update`, `destroy`) to org-scoped common users while preserving unrestricted access for internal callers (`can_communicate_internally`). Replace `ChannelEndpoint.get_permissions()` and the inline `create` authorization check with a single deny-by-default DRF permission class `ChannelPermission` and a bounded-query queryset helper `channels_visible_to` in `weni/internal/channel/permissions.py`. Unify missing and unauthorized object responses to `404` (`{"detail": "Not found."}`), eliminate the per-row `org__project` N+1 on `list`, migrate `weni/internal/channel/tests.py` off the module-level `permission_classes = []` bypass to real route-level `APIClient` flow tests (T01–T17), and release `weni-rp-apps` as a SemVer MINOR (`2.14.0`).

## Technical Context

**Language/Version**: Python `>=3.10,<3.13` (Poetry-managed package `weni-rp-apps`, currently `2.13.2`)

**Primary Dependencies**: Django, Django REST Framework, `drf-nested-routers`, `mozilla-django-oidc`, host RapidPro (`temba.channels.models.Channel`, `temba.orgs.models.OrgRole`, `User.has_org_perm`)

**Storage**: Host RapidPro PostgreSQL database via Django ORM (no new models, no schema changes, no migrations)

**Testing**: Django `TembaTest` + DRF `APIClient` (`force_authenticate`) executed via the host `weni-ai/flows` test runner (`python manage.py test weni.internal.channel.tests`); `black --line-length=119` and `flake8` locally

**Target Platform**: Linux server (reusable Django app package distributed via PyPI and installed in `weni-ai/flows`)

**Project Type**: Reusable Python/Django library (`weni-rp-apps`)

**Performance Goals**: Sustain declared peak of 10 requests per 24-hour window (current internal callers) plus unmeasured common-user traffic monitored post-deploy; bounded query count on `list` (`select_related("org__project")` + at most `1 + matching roles` queries in `channels_visible_to`, independent of org/channel count)

**Constraints**: No `IsAuthenticated` or `AllowAny` on `ChannelEndpoint`; zero migrations / full backward compatibility with deployed `weni-ai/flows`; identical `404` body on missing and unauthorized objects; identical `403` envelope on unknown/malformed/unauthorized `org`; no PII in denial responses; PR under 2,000 changed lines

**Scale/Scope**: Single viewset (`ChannelEndpoint`, 7 actions), 1 new module (`weni/internal/channel/permissions.py`), 2 updated modules (`weni/internal/channel/views.py`, `weni/internal/channel/tests.py`), release metadata (`pyproject.toml`, `CHANGELOG.md`)

## Constitution Check

*GATE: Evaluated before Phase 0 research and re-checked after Phase 1 design.*

| Principle | Pre-Design Gate | Post-Design Re-Check | Notes |
|---|---|---|---|
| I. Version Control and Review | PASS | PASS | PR scoped well below 2,000 changed lines; requires CI green + 1 review. |
| II. Security and Secrets | PASS | PASS | No secrets or new dependencies added. |
| III. Never Trust the Client | PASS | PASS | `user` and `org` treated as untrusted input; non-object bodies safely handled; object actions authorize against stored `channel.org`. |
| IV. Explicit, Scoped Authorization | PASS (with justified departure outside scope) | PASS (with justified departure outside scope) | `ChannelEndpoint` declares `[ChannelPermission]`, denies unmapped actions by default, and removes `IsAuthenticated`. Departure: `InternalGenericViewSet` keeps `IsAuthenticated` for untouched endpoints (tracked as follow-up; see Complexity Tracking). |
| V. Fail Gracefully and Predictably | PASS | PASS | Explicit `401`/`403`/`404` responses; malformed UUIDs return `403`/`404`, never `500`; no swallowed DB errors; no new external calls. |
| VI. Bounded Retry Over REST | N/A | N/A | No outbound REST calls introduced. |
| VII. Scalability and Peak Load | PASS (with justified departure) | PASS (with justified departure) | Stateless design; peak declared (10 req/24h internal); `select_related("org__project")` removes N+1; `channels_visible_to` uses bounded role queries. Departure: `list` remains unpaginated to preserve array response contract (see Complexity Tracking). |
| VIII. Backward-Compatible Data Evolution | PASS | PASS | No schema changes or migrations. |
| IX. Observability and Diagnosable Errors | PASS | PASS | No PII in denial bodies; denials are expected control flow (no error-tracker noise); host correlation ID preserved. |
| X. Code Clarity, Language, and Explicitness | PASS | PASS | English code/comments; `CHANNEL_ACTION_PERMISSIONS` named constant; explicit comments explaining `NotFound` anti-enumeration and inline auth check. |
| XI. Proportional Design | PASS | PASS | Single permission class + single queryset helper; removes duplicated inline check in `create`; reuses RapidPro `OrgRole` / `Group` permissions. |
| XII. Contained Changes | PASS | PASS | Strictly limited to `weni/internal/channel/`, `pyproject.toml`, and `CHANGELOG.md`. |
| XIII. Verification Integrity & Flow-Level Testing | PASS | PASS | Removes module-level `permission_classes = []`; full flow tests T01–T17 through real routes/permissions/persistence, including all refusal paths and parity test T13. |
| XIV. Versioned Contracts & Changelog | PASS | PASS | SemVer MINOR (`2.13.2` → `2.14.0`) + Keep a Changelog `Added`/`Changed` entries. |
| XV. Specification Traceability | PASS | PASS | Spec uses exact `Origin Without Product Spec` format. |
| XVI. No Silent Divergence | N/A | N/A | No Product Spec inherited. |
| XVII. Commit Messages | PASS | PASS | Atomic Conventional Commits during implementation. |

**Gate Result**: PASS (pre-design and post-design). Zero unjustified violations.

## Project Structure

### Documentation (this feature)

```text
specs/001-channel-org-permissions/
├── plan.md                        # This file (/speckit-plan output)
├── research.md                    # Phase 0 research and design decisions
├── data-model.md                  # Phase 1 entities, role mapping, validation rules
├── quickstart.md                  # Phase 1 validation and test execution guide
├── contracts/
│   └── channel-endpoint.md        # Phase 1 HTTP API contract for ChannelEndpoint
└── tasks.md                       # Phase 2 output (/speckit-tasks - not created here)
```

### Source Code (repository root)

```text
weni/
└── internal/
    └── channel/
        ├── permissions.py         # NEW: CHANNEL_ACTION_PERMISSIONS, ChannelPermission, channels_visible_to
        ├── views.py               # MODIFIED: ChannelEndpoint uses ChannelPermission, _get_channel, scoped get_queryset
        ├── tests.py               # MODIFIED: remove permission_classes=[], migrate to APIClient, add T01-T17
        ├── serializers.py         # UNCHANGED (referenced for user/org/project behavior)
        └── urls.py                # UNCHANGED (router mounting channel/ and channels/)
pyproject.toml                     # MODIFIED: SemVer MINOR bump (2.13.2 -> 2.14.0)
CHANGELOG.md                       # MODIFIED: Added & Changed entries for 2.14.0
```

**Structure Decision**: Keep all new authorization logic colocated inside the existing `weni/internal/channel/` Django app alongside `views.py`, `serializers.py`, `urls.py`, and `tests.py`, matching the repository's existing per-subdomain layout (`weni/internal/permissions.py` for shared internal permissions, `weni/internal/channel/permissions.py` for channel-specific authorization).

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Constitution IV departure outside `ChannelEndpoint` (`InternalGenericViewSet` still declares `IsAuthenticated`) | Other endpoints inheriting `InternalGenericViewSet` (`msgs`, `externals`, `flows`, etc.) are out of scope for this feature (Constitution XII). | Changing `InternalGenericViewSet` in this PR would alter authorization across the entire `weni/internal/` namespace without specs or flow tests for each endpoint; tracked as a separate follow-up. |
| Constitution VII departure (`list` remains unpaginated) | `GET /channel/` returns a top-level JSON array consumed by existing internal services (`InternalGenericViewSet.pagination_class = None`). | Enabling pagination would break the response envelope (`[...] -> {"results": [...]}`) for internal callers. Common-user results are bounded to orgs where they hold `channels.channel_list`; pagination is tracked as a follow-up. |

## Inherited Context

- Product Spec: none
- Engineering Spec: `specs/001-channel-org-permissions/spec.md`

## Delivery Sequence

1. **Pre-implementation / pre-merge contract check (Assumption A1)**: Verify `_user_has_org_perm`, `OrgRole`, and `GROUP_PERMISSIONS` against `weni-ai/flows` commit `1e51a6cfa` (must complete before merge; does not block drafting code against the `9e47bb524` snapshot).
2. **Create `weni/internal/channel/permissions.py`**: Implement `CHANNEL_ACTION_PERMISSIONS`, `channels_visible_to`, and `ChannelPermission` (`has_permission` + `has_object_permission`). Must land first because `views.py` imports it.
3. **Update `weni/internal/channel/views.py`**: Wire `permission_classes = [ChannelPermission]`, remove `get_permissions()` and `IsAuthenticated`, remove the inline non-internal block from `create()`, add `_get_channel()` with `check_object_permissions()`, and update `get_queryset()` with `channels_visible_to()` and `select_related("org__project")`.
4. **Migrate and expand `weni/internal/channel/tests.py`**: Remove module-level `permission_classes = []`, migrate existing `ChannelEndpoint` test helpers to `APIClient.force_authenticate` with an internal user, and implement T01–T17 covering all happy, failure, refusal, role-matrix, and parity scenarios.
5. **Run verification**: Execute `black --check`, `flake8`, and `python manage.py test weni.internal.channel.tests` in the host `weni-ai/flows` harness.
6. **Update release metadata**: Bump `pyproject.toml` (`2.13.2` → `2.14.0`) and add `CHANGELOG.md` entries (`Added` + `Changed`, including the Customer Support `retrieve` note from D-11).

**Cross-repository coordination**: `weni-ai/flows` requires no code changes prior to this release (it already defines `User.has_org_perm`, `OrgRole`, and `GROUP_PERMISSIONS`). After `weni-rp-apps` `2.14.0` is published to PyPI, `weni-ai/flows` adopts it via a standard Poetry dependency bump.

## Peak Load Plan

- **Declared peak**: 10 requests in any 24-hour window across all `ChannelEndpoint` actions combined, for current internal callers (`can_communicate_internally`). Common-user traffic is unmeasured prior to rollout (Assumption A7).
- **How this plan sustains it**:
  - Authorization and queryset scoping are 100% stateless (no in-process cache or local disk state), supporting horizontal scaling of host RapidPro workers.
  - `list` adds `select_related("org__project")`, removing the existing 2N per-row query overhead in `ChannelSerializer.to_representation`.
  - `channels_visible_to` uses 1 `Group` query + at most 1 query per role holding the permission (at most 4 queries for `channel_list`), independent of org or channel count.
- **How it is verified**:
  - Attach the source query/dashboard for the 10 req/24h figure before merge (per spec Non-Functional Requirements).
  - Verify bounded query behavior and parity in automated tests (T13).
  - Monitor request volume and latency per action/caller type after deploying to `weni-ai/flows` to replace Assumption A7 with observed common-user traffic data.

## Observability Plan

- **Structured logs added**: None. Authorization denials (`401`/`403`/`404`) are expected control flow (D-09) and produce no new logs or error-tracker events.
- **Correlation identifier**: Provided and propagated by the host `weni-ai/flows` request middleware, unchanged from all other internal endpoints.
- **Error reports**: Unexpected server errors (e.g., database failures) propagate as `500` to the host's existing Elastic APM / error-tracking integration with opaque identifiers; denial responses never include emails or other PII.
- **Signals watched after rollout**: HTTP `2xx`, `401`, `403`, and `404` rates on `ChannelEndpoint` broken down by action and caller type (`can_communicate_internally` vs common user). An unexpected spike in `2xx` from common users on orgs they do not belong to indicates an authorization regression and triggers immediate rollback.

## Rollout and Rollback Plan

- **Rollout**: Direct PyPI release of `weni-rp-apps` `2.14.0` followed by dependency bump in `weni-ai/flows`. No feature flag is required because RapidPro's existing org role permissions (`channels.*`) already gate common-user access. Pre-merge gate: confirm Assumption A1 against `weni-ai/flows` commit `1e51a6cfa`.
- **Backward compatibility window**: Fully backward-compatible with currently deployed `weni-ai/flows` instances; internal callers see unchanged status codes and payloads except unified `{"detail": "Not found."}` on `404` for missing channels.
- **Rollback**: Revert the `weni-rp-apps` dependency version in `weni-ai/flows` back to `2.13.2` and redeploy. Safe at any time, including with requests in flight, because no schema or data format is changed.
- **Migration reversibility**: Not applicable — no database migrations.
