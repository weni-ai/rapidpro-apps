# Engineering Specification: Channel Operations for Org-Scoped Common Users

## Origin Without Product Spec
- Product Spec: none
- Problem: `ChannelEndpoint` (`weni/internal/channel/views.py`) opens only `create` to non-internal authenticated users. Every other action inherits `InternalGenericViewSet` permissions (`IsAuthenticated`, `CanCommunicateInternally`), so common users cannot list, read, update, or delete channels, even in orgs where RapidPro already grants them the `channels.*` permissions.
- Acceptance criteria: AC1 internal services (`can_communicate_internally`) keep unrestricted access to every channel action, as today; AC2 a common user performs `create`, `create_wac`, `list`, `retrieve`, `update`, `partial_update`, and `destroy` only when they hold the mapped `channels.*` permission in the relevant org; AC3 without that permission, `create`, `create_wac`, and `list` with `org` return 403, and `retrieve`, `update`, `partial_update`, and `destroy` return 404, with no state change; AC4 `list` without `org` returns only channels of orgs where the user holds `channels.channel_list`; AC5 a common user cannot act on behalf of another user (a `user` value that differs from the caller returns 403 with no state change); AC6 `create` keeps its existing authorization (email equal to payload user, and `channels.channel_claim` in the org); AC7 anonymous requests are rejected on every action; AC8 `ChannelEndpoint` declares no `IsAuthenticated` and no `AllowAny`.

**Feature Branch**: not created by this command
**Created**: 2026-12-11
**Status**: Draft
**Input**: User description: "Liberar operações de Channel para usuários comuns, com autorização por permissão de org"

## Scope in This Repository

**In scope**
- `ChannelEndpoint` actions: `create`, `create_wac`, `list`, `retrieve`, `update`, `partial_update`, `destroy`.
- New module `weni/internal/channel/permissions.py`.
- Changes to `weni/internal/channel/views.py` required for authorization.
- Tests in `weni/internal/channel/tests.py`.
- `CHANGELOG.md` entry and SemVer MINOR bump of `weni-rp-apps`.

**Out of scope**
- RapidPro/Temba roles and permissions (owned by `weni-ai/flows`).
- Claim views and channel creation flow beyond what authorization needs (`CreateChannelSerializer.create_channel`).
- Dependency checks on `destroy` (flows, campaigns).
- Other internal endpoints (msgs, externals, flows, and every other `InternalGenericViewSet` consumer). They keep `IsAuthenticated` for now; see Constitution Alignment.
- Pagination of `list` (see Constitution Alignment).

**Contract needed from `weni-ai/flows`**
- `User.has_org_perm(org, permission)` keeps the semantics of `_user_has_org_perm`: superuser passes, global (innate) permissions pass, otherwise the permission must be held by the group of the user's role in that org.
- The role-to-group mapping (`OrgRole`) and the role group permission sets stay as they are.

## Current State

- `weni/internal/channel/views.py`
  - `ChannelEndpoint` inherits `viewsets.ModelViewSet` and `InternalGenericViewSet`.
  - `get_permissions()` (lines 38-42) returns `IsAuthenticated` only for `create`; every other action falls back to the inherited `permission_classes`.
  - `create` contains an inline check for non-internal callers (email equal to payload `user`, and `request.user.has_org_perm(project.org, "channels.channel_claim")`).
  - `retrieve`, `update`, and `destroy` load channels with `Channel.objects.get` or `get_object_or_404` directly and never call `get_object()`. DRF object-level permissions are therefore never evaluated today.
  - `get_queryset` filters only by query parameters (`channel_type`, `org`, `exclude_wpp_demo`). It is used by `list` only.
  - `retrieve` returns an empty 404 for a missing channel. `create` returns `{"permission": [...]}` with 403 for an email mismatch or a missing claim permission.
- `weni/internal/views.py:11`: `InternalGenericViewSet.permission_classes = [IsAuthenticated, CanCommunicateInternally]`; `authentication_classes = [InternalOIDCAuthentication]`; `pagination_class = None`.
- `weni/internal/permissions.py`: `CanCommunicateInternally.has_permission` reads `request.user.user_permissions`. This attribute does not exist on `AnonymousUser`, so authentication must be checked first.
- `weni/internal/authenticators.py` and `weni/internal/backends.py`: OIDC Bearer authentication. `can_communicate_internally` is granted from the token claims.
- `weni/internal/channel/serializers.py`
  - `CreateChannelSerializer.create_channel`: if `user_has_org_permission(user, org)` is false, the user is added to `org.administrators`.
  - `ChannelSerializer.to_representation` reads `instance.org.project` per row (an existing N+1 on `list`).
  - `UpdateChannelSerializer.validate_user` resolves `user` by email; `update` sets `modified_by` only when `user` is present.
  - `ChannelWACSerializer.user` is a `UserEmailRelatedField`; `org` is a `ProjectUUIDRelatedField`.
- `weni/internal/channel/urls.py`: routes `channel` (ChannelEndpoint) and `channels` (AvailableChannels).
- `weni/internal/channel/tests.py:23`: `view_class.permission_classes = []` runs at import time and disables permissions for `ChannelEndpoint` for the whole test process. The request helpers authenticate with DRF `APIToken`, which `InternalOIDCAuthentication` does not accept (it accepts Bearer only). Under the current configuration these requests run as `AnonymousUser`. The existing tests therefore never exercise authentication or authorization.
- RapidPro (flows snapshot, see Assumptions A1):
  - `User.has_org_perm = _user_has_org_perm` (`flows-repo/flows/temba/orgs/models.py:2090`; implementation at line 1988). The check order is: superuser passes; anonymous fails; `user.has_perm(permission)` passes (innate, global); otherwise the user's role group in the org must hold the permission.
  - `get_user_role` (line 1046): `user.is_staff` resolves to the Administrators role in every org.
  - `OrgRole.get_orgs(user)` (line 192) returns the orgs in which the user holds that role through the `org_*` relations (`org_admins`, `org_editors`, `org_viewers`, `org_surveyors`).
  - `temba/settings_common.py` `GROUP_PERMISSIONS`: `Customer Support` holds `channels.channel_read` as a global group permission (line 595), so it is innate for every org. Administrators (line 619), Editors (line 760), and Viewers (line 872) hold the channel permissions listed in the request. Surveyors, Marketing, and Agents hold no channel permission.

## Technical Approach

### Components
1. **`weni/internal/channel/permissions.py` (new)**
   - `CHANNEL_ACTION_PERMISSIONS`: maps each action to its RapidPro permission codename.
     - `create`, `create_wac` → `channels.channel_claim`
     - `list` → `channels.channel_list`
     - `retrieve` → `channels.channel_read`
     - `update`, `partial_update` → `channels.channel_update`
     - `destroy` → `channels.channel_delete`
     - Any action not in the map is denied.
   - `ChannelPermission(BasePermission)`: the single authorization point for `ChannelEndpoint`.
   - `channels_visible_to(user, permission)`: returns the channel queryset restricted to the orgs where `user` holds `permission`. Used by `list` without `org`.
2. **`weni/internal/channel/views.py`**
   - Remove `get_permissions()` and the `IsAuthenticated` import.
   - Declare `permission_classes = [ChannelPermission]` on `ChannelEndpoint`. The inherited `authentication_classes` stay unchanged.
   - Remove the inline non-internal block from `create`; its logic moves into `ChannelPermission`.
   - `get_queryset`: for `list` and a non-internal caller without `org`, restrict with `channels_visible_to`. Add `select_related("org__project")` to `list`, because the endpoint is now opened to more callers and the existing per-row query would scale with the result set.
   - `retrieve`, `update`, `partial_update`, `destroy`: load the channel through one helper that raises `NotFound` when it is missing, then call `self.check_object_permissions(request, channel)`.
3. **`weni/internal/channel/tests.py`**: remove the module-level `permission_classes = []` override and authenticate test requests through the real entry point (see Test Strategy).

### Flow through this service
1. The request reaches `ChannelEndpoint` through the router, with `InternalOIDCAuthentication` setting `request.user`.
2. `ChannelPermission.has_permission` runs for every action:
   1. Anonymous caller → deny (DRF answers 401).
   2. `CanCommunicateInternally` passes → allow everything, unchanged from today (the internal path does not check the `user` field, as today).
   3. Action not in `CHANNEL_ACTION_PERMISSIONS` → deny.
   4. `user` field check (see Decision D-05). A present value that differs from `request.user.email` → 403 with `{"permission": ["Authenticated user must match payload user"]}`.
   5. `create` and `create_wac`: resolve `org` from the body to a `Project` by `project_uuid`. Unknown or malformed UUID → 403. Otherwise require `request.user.has_org_perm(project.org, perm)`, or 403 with `{"permission": ["User lacks <perm> on this org"]}`.
   6. `list`: when `org` is present, apply the same resolution and check. When absent, allow; the queryset restricts the rows.
   7. Object actions: allow here; the object check runs in `has_object_permission`.
3. The view runs. For `retrieve`, `update`, `partial_update`, and `destroy` it loads the channel (404 if missing) and calls `check_object_permissions`.
4. `ChannelPermission.has_object_permission` (internal → allow; otherwise `request.user.has_org_perm(channel.org, perm)`, else raise `NotFound`). The org comes from the stored channel, never from a client-supplied value.

Code sketch (illustrative; the implementation follows the existing module style):

```python
class ChannelPermission(BasePermission):
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False  # IsAuthenticated is forbidden; check inline, before CanCommunicateInternally
        if CanCommunicateInternally().has_permission(request, view):
            return True
        permission = CHANNEL_ACTION_PERMISSIONS.get(view.action)
        if permission is None:
            return False
        # ... user-field match, org resolution, has_org_perm; raise PermissionDenied(detail={"permission": [...]}) on refusal
        return True

    def has_object_permission(self, request, view, channel):
        if CanCommunicateInternally().has_permission(request, view):
            return True
        permission = CHANNEL_ACTION_PERMISSIONS[view.action]
        if not request.user.has_org_perm(channel.org, permission):
            raise NotFound()  # same response as a missing channel; see D-03
        return True
```

### `list` without `org` (`channels_visible_to`)
- If `user.has_perm(permission)` (innate, global), return all channels. This mirrors `_user_has_org_perm`.
- Otherwise, for each `OrgRole` whose group holds the permission (`role.group.permissions` filtered by app label and codename), union `role.get_orgs(user)` and filter `org__in` that set.
- The number of queries is bounded by the number of roles (four today), independent of the number of orgs. Calling `has_org_perm` once per org is rejected because it is an N+1 loop (Constitution VII).
- A parity test asserts that the helper returns the same orgs as `has_org_perm` for every role (see T13).

### Alternatives rejected
- **Helper called from each action**: easy to forget, duplicates the decision, and has no deny-by-default. A permission class declares the action map once and fails closed.
- **Keep `get_permissions()` with more branches**: hides the rule in a method and bypasses DRF's object-permission contract. A declared `permission_classes` entry is explicit and testable.
- **403 for object actions**: reveals that a channel UUID exists in another org (cross-tenant enumeration).
- **`user.get_org()`**: rejected by the request decision, because a user can belong to several orgs.
- **Hardcoded role-to-permission table in weni**: duplicates RapidPro configuration. The helper reads the role groups that RapidPro already maintains.
- **Per-org `has_org_perm` loop for `list`**: N+1 (Constitution VII).
- **Keep `IsAuthenticated` on `ChannelEndpoint`**: forbidden by Constitution IV.

## Contracts

Public interface: the HTTP API of `ChannelEndpoint`, mounted at `channel/` (`weni/internal/channel/urls.py`).

| Action | Internal (`can_communicate_internally`) | Common user with permission in the org | Common user without permission |
|---|---|---|---|
| `POST /channel/` (`create`) | unchanged | 200 | 403 `{"permission": [...]}` |
| `POST /channel/create_wac/` | unchanged | 200 | 403 `{"permission": [...]}` |
| `GET /channel/` (no `org`) | unchanged | rows of orgs where the user holds `channel_list` | rows filtered; possibly `[]` |
| `GET /channel/?org=<uuid>` | unchanged | 200 | 403 `{"permission": [...]}` (also for unknown or malformed `org`) |
| `GET /channel/<uuid>/` | unchanged | 200 | 404 |
| `PUT` / `PATCH /channel/<uuid>/` | unchanged | 200 | 404 |
| `DELETE /channel/<uuid>/` | unchanged | 200 | 404 |
| Any action, anonymous | 401 | 401 | 401 |

- **Changed for internal callers**: a missing channel on `retrieve`, `update`, `partial_update`, and `destroy` now answers 404 with body `{"detail": "Not found."}` instead of an empty body. The status code is unchanged. The body is unified with the denied response so that a common user cannot tell a missing channel from a channel in another org.
- **Changed for internal callers**: none other.
- **SemVer impact**: MINOR for `weni-rp-apps`. The change is additive for common callers and does not change any internal response except the 404 body above. No deprecation path is required.
- **CHANGELOG.md**: `Added` (common users can operate channels scoped by org permissions); `Changed` (404 body on missing channels for object actions).

## Data Model and Migrations

No persisted state is added or changed. No migrations. The change is compatible with the currently deployed flows version because it only changes authorization in this package.

## Non-Functional Requirements

- **Peak load (declared)**: 10 requests in any 24-hour window, all `ChannelEndpoint` actions combined, measured for the current internal callers (`can_communicate_internally`). Because it is a maximum over a 24-hour window, any shorter window is bounded by the same figure. Source: team report, with no dashboard or query attached. The figure must be attached before merge so it can be audited. It does not include traffic from common users, which is unmeasured (see Assumption A7).
- **Pagination**: `list` remains unpaginated, as today (`InternalGenericViewSet.pagination_class = None`). Its result set for a common user is limited to the orgs where they hold `channel_list`. See Constitution Alignment.
- **Query count**: `list` uses `select_related("org__project")`. `channels_visible_to` issues a bounded number of queries (at most one group-permission check per role plus one membership query per role that holds the permission).
- **Observability**
  - Denials are expected control flow. They are not errors, are not sent to the error tracker, and add no new logs.
  - Denial bodies never contain the caller's email or any other personal data. The existing email-bearing message in `CreateChannelSerializer.create` is out of scope and recorded in Constitution Alignment.
  - Correlation is provided by the host request identifier, as for every other endpoint.
- **Failure handling**
  - There are no external calls in the new code paths.
  - Database errors propagate as 500 and are not swallowed.
  - A malformed `org` or `user` value is a denial (403) for common users, never a 500.
  - `destroy` keeps its existing behavior: `channel.release(user)` followed by `publish_channel_event`. These are not atomic today; this change does not alter that and it is recorded as a follow-up.
- **Trust boundary**
  - The only trusted identity is `request.user`, set by OIDC authentication.
  - `org` and `user` values in the body or query are untrusted input. They are used only to decide authorization against `request.user`.
  - Object actions authorize against the channel's stored org, never against a client-supplied org.
  - Every request is authorized on the server, regardless of client behavior.
- **Non-object request bodies**: if the body is not a JSON object, the `user` and `org` lookups treat the field as absent. The serializer then rejects the request as it does today.

## Test Strategy

Every acceptance criterion maps to at least one test in `weni/internal/channel/tests.py`. Tests call the real URL routes through the DRF `APIClient`. They authenticate with `force_authenticate` (authentication is covered by the anonymous-request tests). They must not set `permission_classes`, patch `ChannelPermission`, or call view methods directly. The publisher `publish_channel_event` is patched as an external boundary, as today.

| ID | Scenario | Criteria | Expected |
|---|---|---|---|
| T01 | Internal user (`can_communicate_internally`) performs every action, with or without `user` in the request | AC1 | Same results as the current suite |
| T02 | Common user with `channel_claim` in org A: `create` and `create_wac` in A | AC2, AC6 | 200, channel created with `created_by` = caller |
| T03 | Common user with `channel_list`/`channel_read`/`channel_update`/`channel_delete` in A: list, retrieve, update, partial_update, destroy on A's channels | AC2 | 200, state changed as expected |
| T04 | Common user without permission in A (role Agents or Surveyors): every action on A | AC3 | create/create_wac/list?org → 403 envelope; object actions → 404; no state change |
| T05 | Common user with permission in A operates a channel of org B (no permission) | AC3 | retrieve, update, partial_update, destroy → 404 with the same body as a missing UUID; B's channel unchanged |
| T06 | `list` without `org`, user in A (Viewers) and B (no permission) | AC4 | Only A's channels returned |
| T07 | `list` with `org=B` (no permission) and with `org=<unknown uuid>` | AC3 | Both 403 with the same body |
| T08 | Another user's email in `create`, `create_wac`, `update`, `partial_update`, and `destroy` `user` | AC5 | 403 on the first four; destroy → 403; no state change |
| T09 | `update` or `partial_update` without `user` | AC2 | 200, `modified_by` unchanged (today's behavior) |
| T10 | `create` and `create_wac` without `user` | AC2 | 400, no channel created |
| T11 | Viewers role: `retrieve` and `list` allowed; `update`, `partial_update`, `destroy` denied | AC2, AC3 | 200 for read actions; 404 for write actions; state unchanged |
| T12 | Customer Support role: `list` (no org) excludes all channels; `list?org=` → 403; `update` and `destroy` → 404; `retrieve` of a channel in another org → 200 (innate `channel_read`, D-11) | AC2, AC3, AC4 | As stated; state unchanged |
| T13 | Parity: `channels_visible_to(user, perm)` equals `[c for c in channels if user.has_org_perm(c.org, perm)]` for each role and for an innate permission | AC4 | Identical sets |
| T14 | Anonymous request on every action | AC7 | 401 on every action; state unchanged |
| T15 | `create` for a common user with `channel_claim`, but whose membership is not in `org.administrators`, after the claim | AC6 | Caller is not added to any org role by the claim flow (`user_has_org_permission` is already true for Administrators and Editors) |
| T16 | `create` for a common user with a malformed `org` UUID | AC3 | 403, not 500 |
| T17 | Static check: no `IsAuthenticated` or `AllowAny` in `ChannelEndpoint` MRO permission lists | AC8 | Test asserts `ChannelEndpoint.permission_classes` contains no `IsAuthenticated` or `AllowAny` (test only; not a mock of the permission) |

Existing tests that authenticate with `APIToken` must be migrated to `force_authenticate` with an internal user, or they will run as anonymous and fail once the permission is active.

Failure paths (T04, T05, T07, T08, T14, T16) are required by Constitution XIII and assert that persisted state is unchanged.

## Rollout and Rollback

1. **Before merge**: confirm Assumption A1 by checking the role matrix and `_user_has_org_perm` against commit `1e51a6cfa` of `weni-ai/flows`. The local snapshot does not contain that commit.
2. **Merge** through a pull request under 2,000 changed lines, with CI green and at least one approved review (Constitution I).
3. **Release** `weni-rp-apps` as a MINOR version with the CHANGELOG entry. `weni-ai/flows` picks it up by dependency bump. No migration and no feature flag: the RapidPro roles already gate access, and the change is reversible by version.
4. **Rollback**: revert the dependency version in flows. No data is written or migrated, so rollback is safe at any time, including with requests in flight.
5. **Post-deploy checks**: watch 2xx and 403/404 rates on `ChannelEndpoint` per action and per caller type. A sudden rise in 2xx for callers without `can_communicate_internally` on orgs they do not belong to indicates a regression and triggers rollback.

## Constitution Alignment

| Principle | Status | Notes |
|---|---|---|
| I. Version Control and Review | Complies | PR under 2,000 changed lines; CI and review required. |
| II. Security and Secrets | Complies | No secrets or dependencies added. |
| III. Never Trust the Client | Complies | `user`, `org`, and the object's org are validated server-side; malformed values deny; object actions use the stored org. |
| IV. Explicit, Scoped Authorization | Complies for `ChannelEndpoint`; departure outside it | `ChannelEndpoint` declares `ChannelPermission`, which denies by default, and no longer uses `IsAuthenticated` or `AllowAny`. **Departure (justified)**: `InternalGenericViewSet` still declares `IsAuthenticated` for the other internal endpoints. Removing it there changes every endpoint in the internal namespace and is outside this feature's scope; it is tracked as a follow-up. This change removes the `IsAuthenticated` from `ChannelEndpoint` and does not add any. |
| V. Fail Gracefully | Complies | Explicit denials; no swallowed exceptions; no external calls. `destroy` atomicity is pre-existing and recorded as a follow-up. |
| VI. Bounded Retry Over REST | Not applicable | No inter-service calls in this change. |
| VII. Scalability and Peak Load | Peak declared: 10 requests per 24 h, current internal callers (see Non-Functional Requirements). **Departure (justified)**: `list` stays unpaginated. The response is a JSON array consumed by internal clients, and pagination would change the contract. The result set for common users is limited to their orgs. A bounded list is tracked as a follow-up. Added `select_related` removes the per-row query on `list`. |
| VIII. Backward-Compatible Data Evolution | Complies | No schema change. |
| IX. Observability and Diagnosable Errors | Complies | No PII in denial bodies; no new error reports; host correlation id. The existing email-bearing message in `CreateChannelSerializer.create` (`User {user.email} is not allowed...`) is pre-existing and recorded as a follow-up. |
| X. Code Clarity, Language, and Explicitness | Complies | English identifiers and comments; the action-to-permission map is a named constant; comments explain why `NotFound` is used for denied objects and why `IsAuthenticated` is not used. |
| XI. Proportional Design | Complies | One permission class and one queryset helper; the duplicated inline check in `create` is removed; no hardcoded role table. |
| XII. Contained Changes | Complies | Claim flow is changed only for authorization. The other internal endpoints are untouched. |
| XIII. Verification Integrity | Complies (with the test migration) | Real routes, real permission classes, refusal paths, parity test. Existing module-level `permission_classes = []` is removed so that tests stop bypassing the contract they claim to prove. |
| XIV. Versioned Contracts and Changelog | Complies | SemVer MINOR; CHANGELOG `Added` and `Changed`. |
| XV. Specification Traceability | Complies | Origin section in the required format; no Product Spec. |
| XVI. No Silent Divergence | Not applicable | No Product Spec, so nothing to diverge from. |
| XVII. Commit Messages | Complies (for implementation) | Conventional Commits, one logical change per commit. |

## Implementation Decisions

- **D-01 Permission class.** `ChannelPermission` in `weni/internal/channel/permissions.py` is the only authorization point for `ChannelEndpoint`. Rationale: one declared place, deny by default, DRF object-permission contract.
- **D-02 Deny by default.** Any action missing from `CHANNEL_ACTION_PERMISSIONS` is denied for common users.
- **D-03 Status codes.** `create`, `create_wac`, and `list` with `org` → 403 with the envelope `{"permission": [...]}` (the same envelope `create` returns today). Object actions → 404 for both missing and forbidden channels, with the same body. Rationale: a 403 on an object would reveal that the UUID exists in another org.
- **D-04 List scope.** `list` without `org` is restricted to the orgs where the user holds `channel_list` (`channels_visible_to`). `list` with `org` is refused with 403 when the user lacks the permission, so a non-member cannot distinguish "no such org" from "no access".
- **D-05 `user` field rule.** For a common caller, a present `user` must equal `request.user.email`, or the request is refused with 403 (any action that accepts the field: `create`, `create_wac`, `update`, `partial_update`, `destroy`). If absent: `create` and `create_wac` return 400 (field required, as today); `destroy` returns 404 (as today); `update` and `partial_update` leave `modified_by` unchanged (as today). No authorization decision depends on this field, because authorization always uses `request.user`.
- **D-06 Object authorization in the view.** `retrieve`, `update`, `partial_update`, and `destroy` load the channel through one helper and call `check_object_permissions`. The explicit call is required because these actions do not use `get_object()`.
- **D-07 Anonymous check first.** `CanCommunicateInternally` is evaluated only after confirming the user is authenticated, because `AnonymousUser` has no `user_permissions`.
- **D-08 Helper mirrors RapidPro.** `channels_visible_to` reproduces `_user_has_org_perm` for non-staff users: innate permission → all orgs; otherwise the orgs of the roles whose group holds the permission. It does not implement the `is_staff` rule (see A3).
- **D-09 No new telemetry.** Denials are not logged or reported (see Non-Functional Requirements).
- **D-10 Response envelopes preserved.** The existing `create` and `create_wac` denial envelope is kept so that existing consumers of the 403 keep working.
- **D-11 Customer Support read scope (Q1, option A).** `retrieve` uses `has_org_perm` as-is, so a Customer Support user can read a channel in any org. `list` without `org` stays membership-based because `channel_list` is not innate. The asymmetry is accepted and must be stated in the release notes.

## Open Questions

- **Q1 (resolved: option A).** `Customer Support` keeps the innate global `channels.channel_read`, so `retrieve` follows RapidPro semantics across every org. `list` remains restricted to memberships. Recorded as decision D-11.

- **Q2 (resolved).** Peak declared as 10 requests per 24-hour window for the current internal callers of `ChannelEndpoint`, per the team's report. Recorded in Non-Functional Requirements. The source is still to be attached (see A7).

## Assumptions

- **A1 (flows snapshot).** The permission logic and the role matrix were read from `/home/rafaelsoares/weni/weni-ai/flows-repo/flows` (HEAD `9e47bb524`). The commit cited in the request, `1e51a6cfa`, is not in that clone. The role matrix matches the request. `_user_has_org_perm` must be re-verified against `1e51a6cfa` before merge.
- **A2 (`has_org_perm`).** `User.has_org_perm` is `_user_has_org_perm` (`flows-repo/flows/temba/orgs/models.py:2090`).
- **A3 (no staff common users).** `get_user_role` maps `is_staff` to Administrators in every org. This spec assumes common users are never `is_staff`. The implementation must verify this for the accounts created by `InternalOIDCAuthenticationBackend` (`weni/internal/backends.py`), which does not set `is_staff`. If any common user can be staff, `has_org_perm` grants access in every org and `channels_visible_to` does not match it (D-08).
- **A4 (anonymous user).** `AnonymousUser` has no `user_permissions` attribute, so `CanCommunicateInternally` raises on anonymous requests if called first.
- **A5 (existing tests).** `InternalOIDCAuthentication` accepts only Bearer tokens. Tests that send `Token` headers run as anonymous when permissions are disabled, so the existing channel tests do not prove authentication or authorization.
- **A6 (innate permission scope).** Customer Support's `channels.channel_read` is a Django group permission, so `user.has_perm` is true for that user. This is the basis of Q1.
- **A7 (peak scope and source).** The declared peak (10 requests per 24 h) is a team report for current internal callers, with no source attached. It excludes common-user traffic, which is unmeasured once this change is live. The post-deploy checks in Rollout and Rollback are the mechanism that replaces this assumption with data.
