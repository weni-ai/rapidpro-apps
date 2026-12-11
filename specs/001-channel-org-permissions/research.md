# Research: Channel Operations for Org-Scoped Common Users

**Feature**: `001-channel-org-permissions`
**Date**: 2026-12-11
**Spec**: [spec.md](./spec.md)

## R-01: Authorization Architecture on `ChannelEndpoint`

- **Decision**: Replace `ChannelEndpoint.get_permissions()` and the inline non-internal check in `create()` with a single DRF permission class `ChannelPermission(BasePermission)` in `weni/internal/channel/permissions.py`, declared via `permission_classes = [ChannelPermission]` on `ChannelEndpoint`.
- **Rationale**:
  - Satisfies Constitution IV: explicit, scoped, deny-by-default authorization with no `IsAuthenticated` and no `AllowAny` in `ChannelEndpoint`'s MRO permission list.
  - Centralizes the action-to-permission mapping (`CHANNEL_ACTION_PERMISSIONS`) as a named constant (Constitution X) so any unmapped action fails closed.
  - Uses DRF's native `has_permission` + `has_object_permission` lifecycle instead of ad-hoc view helpers.
- **Alternatives considered**:
  - Keeping `get_permissions()` with per-action branches: hides authorization rules in view logic and cannot cleanly enforce object-level checks.
  - Composing `IsAuthenticated` with a custom permission: explicitly forbidden by Constitution IV.
  - Calling a helper function inside each view method: easy to omit on new actions and breaks deny-by-default.

## R-02: Anonymous User Ordering Before `CanCommunicateInternally`

- **Decision**: Check `bool(request.user and request.user.is_authenticated)` at the start of `ChannelPermission.has_permission` before invoking `CanCommunicateInternally().has_permission(request, view)`.
- **Rationale**:
  - `weni/internal/permissions.py` accesses `request.user.user_permissions.filter(...)`. `django.contrib.auth.models.AnonymousUser` has no `user_permissions` attribute, so calling `CanCommunicateInternally` on an anonymous request raises `AttributeError`.
  - Returning `False` when unauthenticated causes DRF (with `InternalOIDCAuthentication` configured) to respond with `401 Unauthorized` without using DRF's forbidden `IsAuthenticated` class.
- **Alternatives considered**:
  - Modifying `CanCommunicateInternally` globally in `weni/internal/permissions.py`: out of scope per Constitution XII (would affect all other `InternalGenericViewSet` consumers).

## R-03: Query-Efficient `channels_visible_to(user, permission)`

- **Decision**: Implement `channels_visible_to(user, permission)` in `weni/internal/channel/permissions.py` as:
  1. If `not user or user.is_anonymous`: return `Channel.objects.none()`.
  2. If `user.is_superuser or user.has_perm(permission)`: return `Channel.objects.all()` (mirrors `temba.orgs.models._user_has_org_perm` for superusers and innate global permissions such as Customer Support's `channels.channel_read`).
  3. Split `permission` into `(app_label, codename)` and query `Group.objects.filter(name__in=[role.group_name for role in OrgRole], permissions__content_type__app_label=app_label, permissions__codename=codename).values_list("name", flat=True)` in a single query.
  4. For each `role` in `OrgRole` whose `group_name` is in the matched set, collect org primary keys from `role.get_orgs(user).values_list("id", flat=True)` into a set.
  5. If the set is empty, return `Channel.objects.none()`; otherwise return `Channel.objects.filter(org_id__in=org_ids)`.
- **Rationale**:
  - Verified against `temba/orgs/models.py` (`flows-repo/flows`, HEAD `9e47bb524`): `OrgRole` defines 5 roles (`ADMINISTRATOR`, `EDITOR`, `VIEWER`, `AGENT`, `SURVEYOR`), each exposing `group_name` and `get_orgs(user)`.
  - Querying `Group` directly in one query instead of reading `role.group` per role avoids both 5 separate `Group` lookups and potential stale `@cached_property` state on `OrgRole.group` across test transactions.
  - Total query count is bounded by `1 + count(roles holding permission)` (at most 4 queries for `channels.channel_list`, where Administrators, Editors, and Viewers hold it), completely independent of the number of orgs or channels (Constitution VII).
  - Mirrors `_user_has_org_perm` for all non-staff users (verified by parity test T13). Staff users are excluded by Assumption A3 (`InternalOIDCAuthenticationBackend.create_user` does not set `is_staff`).
- **Alternatives considered**:
  - Iterating orgs and calling `user.has_org_perm(org, permission)`: N+1 query loop, rejected under Constitution VII.
  - Hardcoding role names (`Administrators`, `Editors`, `Viewers`) in `weni-rp-apps`: duplicates RapidPro's `GROUP_PERMISSIONS` configuration and drifts if RapidPro changes role permissions.

## R-04: Object Lookup and Anti-Enumeration (`404 Not Found`)

- **Decision**: Add a single private helper `_get_channel(self, request, uuid)` on `ChannelEndpoint` used by `retrieve`, `update`, `partial_update`, and `destroy`. It fetches `Channel` by `uuid`, raises DRF `NotFound()` when missing or invalid, and invokes `self.check_object_permissions(request, channel)`. `ChannelPermission.has_object_permission` raises `NotFound()` when `request.user.has_org_perm(channel.org, permission)` is false.
- **Rationale**:
  - Existing `retrieve`, `update`, and `destroy` do not call `self.get_object()`, so DRF never invokes `has_object_permission` unless `check_object_permissions` is called explicitly.
  - Raising `NotFound()` in both missing-channel and unauthorized-channel paths guarantees identical status (`404`) and response body (`{"detail": "Not found."}`), preventing cross-tenant channel UUID enumeration.
  - Authorization always inspects `channel.org` from the database, never client-supplied input (Constitution III & IV).
- **Alternatives considered**:
  - Returning `403 Forbidden` on unauthorized object actions: leaks existence of channel UUIDs belonging to other orgs.
  - Switching `ChannelEndpoint` to `get_object()` everywhere: `get_queryset()` applies `list`-specific query parameters (`channel_type`, `org`, `exclude_wpp_demo`), which are not part of object-action contracts and could introduce unintended side effects on `retrieve`/`update`/`destroy`.

## R-05: Input Handling for `user`, `org`, and Non-Object Request Bodies

- **Decision**:
  - Extract body fields via a safe helper checking `isinstance(request.data, Mapping)` so non-object JSON payloads (arrays, primitives) treat `user` and `org` as absent without raising `AttributeError`.
  - For `destroy`, read `user` from `request.query_params.get("user")`. For `create`, `create_wac`, `update`, `partial_update`, read `user` from `request.data.get("user")` (when `request.data` is a `Mapping`).
  - For common callers: if `user` is present (`is not None`) and `user != request.user.email`, raise `PermissionDenied(detail={"permission": ["Authenticated user must match payload user"]})`.
  - For `create`, `create_wac`, and `list` (when `org` query param is present): resolve `Project.objects.get(project_uuid=org_uuid)` catching `(Project.DoesNotExist, django_exceptions.ValidationError, ValueError, TypeError)`. Missing, unknown, or malformed `org` raises `PermissionDenied(detail={"permission": [f"User lacks {permission} on this org"]})`.
- **Rationale**:
  - Preserves the exact 403 envelope `{"permission": [...]}` already returned by `create` (D-10).
  - Prevents 500 errors on malformed UUIDs or non-object bodies (Constitution V, T16).
  - Keeps `org` enumeration impossible on `list?org=<uuid>` and `create`/`create_wac` because unknown orgs and unauthorized orgs return the same 403 body (D-03, D-04, T07).
- **Alternatives considered**:
  - Returning `400 Bad Request` for malformed `org` before permission check: would leak whether an `org` UUID format/existence check passed before authorization and contradicts spec AC3/T16.

## R-06: Eliminating N+1 on `list`

- **Decision**: Apply `.select_related("org__project")` to the base queryset in `ChannelEndpoint.get_queryset()`.
- **Rationale**: `ChannelSerializer.to_representation` accesses `instance.org.project.project_uuid` for every serialized channel. Without `select_related("org__project")`, listing N channels triggers 2N extra queries (`org` and `project` per row). Adding `select_related("org__project")` resolves both relations in the initial SQL join (Constitution VII).
- **Alternatives considered**: None — `select_related` is standard Django ORM practice with zero contract impact.

## R-07: Test Harness Migration in `weni/internal/channel/tests.py`

- **Decision**:
  - Remove module-level `view_class = ChannelEndpoint` / `view_class.permission_classes = []` (lines 22–23 of `weni/internal/channel/tests.py`).
  - Migrate `ChannelEndpoint` request helpers in `TembaRequestMixin` to use DRF `APIClient` with `force_authenticate(user=...)`, authenticating existing test cases with an internal user carrying `can_communicate_internally`.
  - Add full flow tests covering T01–T17 through the real URL routes (`channel-list`, `channel-detail`, `channel-create-wac`), patching only external boundaries (`publish_channel_event`, `WhatsAppCloudType.activate`).
  - Leave `ListChannelAvailableTestCase` (`AvailableChannels`) untouched (out of scope per Constitution XII).
- **Rationale**:
  - `TembaRequestMixin` currently sends `Authorization: Token <key>` headers, which `InternalOIDCAuthentication` ignores (it only accepts `Bearer` tokens). The old tests only passed because line 23 stripped `permission_classes` globally, violating Constitution XIII.
  - Using `APIClient.force_authenticate` exercises the real URL routing, viewset dispatch, `ChannelPermission.has_permission`, `ChannelPermission.has_object_permission`, queryset filtering, serializers, and ORM persistence.
- **Alternatives considered**:
  - Mocking `InternalOIDCAuthentication` or JWT verification for every test: unnecessarily couples permission tests to OIDC token parsing; anonymous tests (T14) already verify the unauthenticated rejection path through `InternalOIDCAuthentication`.

## R-08: Pre-Merge Verification of `weni-ai/flows` Commit `1e51a6cfa`

- **Decision**: Treat Assumption A1 as an explicit pre-merge gate: verify `_user_has_org_perm`, `OrgRole`, and `GROUP_PERMISSIONS` against `weni-ai/flows` commit `1e51a6cfa` (not present in the local `9e47bb524` snapshot) before merging the PR.
- **Rationale**: `ChannelPermission` and `channels_visible_to` rely on RapidPro's `User.has_org_perm` and `OrgRole` contract. Any divergence in `1e51a6cfa` must be caught before releasing `weni-rp-apps`.
- **Alternatives considered**: None.
