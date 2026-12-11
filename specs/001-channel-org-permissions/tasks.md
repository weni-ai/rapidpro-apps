# Tasks: Channel Operations for Org-Scoped Common Users

**Input**: Design documents from `/specs/001-channel-org-permissions/`
**Prerequisites**: `plan.md` (required), `spec.md` (required), `research.md`, `data-model.md`, `contracts/channel-endpoint.md`, `quickstart.md`

**Tests**: Explicitly requested by `spec.md` (Test Strategy T01–T17) and Constitution XIII (Verification Integrity and Flow-Level Testing). All flow tests run through real URL routes and DRF `APIClient.force_authenticate` without bypassing `ChannelPermission`.

**Organization**: Tasks are grouped by functional user story mapped to Acceptance Criteria AC1–AC8 so each increment can be implemented and verified cleanly.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (`US1`, `US2`, `US3`, `US4`)
- Every task includes exact file paths

## Path Conventions

- Django app source: `weni/internal/channel/` (`permissions.py`, `views.py`, `tests.py`)
- Release metadata: `pyproject.toml`, `CHANGELOG.md`

---

## Phase 1: Setup & Pre-Implementation Verification

**Purpose**: Confirm host RapidPro contract assumptions before writing or merging authorization code.

- [ ] T001 Verify RapidPro `_user_has_org_perm`, `OrgRole`, and `GROUP_PERMISSIONS` against `weni-ai/flows` commit `1e51a6cfa` (Assumption A1) and confirm `InternalOIDCAuthenticationBackend` in `weni/internal/backends.py` does not set `is_staff` (Assumption A3)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core authorization module, `ChannelEndpoint` permission wiring, and test harness migration that MUST complete before user story verification can pass.

**⚠️ CRITICAL**: No user story work can be validated until `ChannelPermission` is wired and the module-level `permission_classes = []` bypass is removed.

- [X] T002 Create `weni/internal/channel/permissions.py` defining `CHANNEL_ACTION_PERMISSIONS` (`create`/`create_wac` → `channels.channel_claim`, `list` → `channels.channel_list`, `retrieve` → `channels.channel_read`, `update`/`partial_update` → `channels.channel_update`, `destroy` → `channels.channel_delete`), a safe `Mapping` body-field extraction helper (handling non-object JSON payloads), and `ChannelPermission(BasePermission)` base `has_permission` logic (anonymous check before `CanCommunicateInternally`, internal bypass, deny-by-default for unmapped actions, and self-only `user` email check returning `403` with `{"permission": ["Authenticated user must match payload user"]}`)
- [X] T003 Implement `channels_visible_to(user, permission)` in `weni/internal/channel/permissions.py` returning `Channel.objects.none()` for anonymous users, `Channel.objects.all()` for `user.is_superuser or user.has_perm(permission)`, and otherwise querying `Group` in a single query across `OrgRole` group names and unioning `role.get_orgs(user)` IDs into `Channel.objects.filter(org_id__in=org_ids)`
- [X] T004 Update `ChannelEndpoint` in `weni/internal/channel/views.py` to declare `permission_classes = [ChannelPermission]` and remove `get_permissions()` and the `IsAuthenticated` import (AC8)
- [X] T005 Remove module-level `view_class.permission_classes = []` in `weni/internal/channel/tests.py` and migrate `TembaRequestMixin` helpers to DRF `APIClient` with `force_authenticate` using an internal user (`can_communicate_internally`) so existing tests exercise real routing and permissions

**Checkpoint**: Foundation ready — `ChannelEndpoint` enforces `ChannelPermission` and existing internal tests run through the real permission layer.

---

## Phase 3: User Story 1 - Internal Callers & Anonymous Rejection (Priority: P1) 🎯 MVP

**Goal**: Preserve unrestricted access for internal services (`can_communicate_internally`) across all 7 actions, reject anonymous callers with `401` on every action, and guarantee `IsAuthenticated` and `AllowAny` are absent from `ChannelEndpoint`.

**Independent Test**: Execute T01, T14, and T17 in `weni/internal/channel/tests.py` via `python manage.py test weni.internal.channel.tests`.

- [X] T006 [P] [US1] Add flow test T01 in `weni/internal/channel/tests.py` verifying an internal user (`can_communicate_internally`) succeeds on all 7 `ChannelEndpoint` actions (`create`, `create_wac`, `list`, `retrieve`, `update`, `partial_update`, `destroy`), with or without `user` matching the caller (AC1)
- [X] T007 [P] [US1] Add flow test T14 in `weni/internal/channel/tests.py` verifying anonymous requests return `401 Unauthorized` on all 7 `ChannelEndpoint` actions and leave persisted DB state unchanged (AC7)
- [X] T008 [P] [US1] Add static guard test T17 in `weni/internal/channel/tests.py` asserting `ChannelEndpoint.permission_classes` (and MRO) contains no `IsAuthenticated` or `AllowAny` (AC8)

**Checkpoint**: Internal callers retain full access, anonymous callers are rejected on every action, and AC1/AC7/AC8 are proven.

---

## Phase 4: User Story 2 - Org-Scoped `create` & `create_wac` for Common Users (Priority: P1)

**Goal**: Allow common users holding `channels.channel_claim` in the target org to create channels via `POST /channel/` and `POST /channel/create_wac/`, while rejecting missing/unknown/malformed `org` UUIDs, unauthorized orgs, and mismatched `user` emails with `403`.

**Independent Test**: Execute T02, T10, T15, and T16 in `weni/internal/channel/tests.py` via `python manage.py test weni.internal.channel.tests`.

- [X] T009 [US2] Implement `create` and `create_wac` org resolution in `ChannelPermission.has_permission` in `weni/internal/channel/permissions.py`: resolve `Project.objects.get(project_uuid=org_uuid)` catching `(Project.DoesNotExist, ValidationError, ValueError, TypeError)` and check `request.user.has_org_perm(project.org, "channels.channel_claim")`, raising `PermissionDenied(detail={"permission": ["User lacks channels.channel_claim on this org"]})` on failure
- [X] T010 [US2] Remove the duplicated inline non-internal authorization block from `ChannelEndpoint.create` in `weni/internal/channel/views.py`
- [X] T011 [P] [US2] Add flow tests T02, T10, T15, and T16 in `weni/internal/channel/tests.py` covering authorized `create`/`create_wac` (`200`, `created_by` = caller), absent `user` (`400`, no channel created), non-admin user with `channel_claim` not added to `org.administrators`, and malformed `org` UUID (`403`, not `500`, DB unchanged) (AC2, AC3, AC6)

**Checkpoint**: Common users can create channels only in orgs where they hold `channels.channel_claim`, and AC6 is preserved without duplicated view logic.

---

## Phase 5: User Story 3 - Org-Scoped `list` for Common Users & N+1 Removal (Priority: P1)

**Goal**: Scope `GET /channel/` without `org` to orgs where the common user holds `channels.channel_list`, reject unknown/malformed/unauthorized `GET /channel/?org=<uuid>` with `403`, and eliminate the per-row `org__project` N+1 query.

**Independent Test**: Execute T06, T07, and T13 in `weni/internal/channel/tests.py` via `python manage.py test weni.internal.channel.tests`.

- [X] T012 [US3] Implement `list` with `org` query-parameter resolution in `ChannelPermission.has_permission` in `weni/internal/channel/permissions.py`: when `org` is present, resolve `Project.objects.get(project_uuid=org_uuid)` catching `(Project.DoesNotExist, ValidationError, ValueError, TypeError)` and require `request.user.has_org_perm(project.org, "channels.channel_list")`, raising `PermissionDenied(detail={"permission": ["User lacks channels.channel_list on this org"]})` on failure
- [X] T013 [US3] Update `ChannelEndpoint.get_queryset` in `weni/internal/channel/views.py` to add `.select_related("org__project")` and apply `channels_visible_to(self.request.user, "channels.channel_list")` when `self.action == "list"`, caller is non-internal, and `org` query param is absent
- [X] T014 [P] [US3] Add flow tests T06, T07, and T13 in `weni/internal/channel/tests.py` covering `list` without `org` (only authorized orgs returned), `list?org=` for unauthorized and unknown UUID (identical `403` body), and `channels_visible_to` parity against `has_org_perm` across every `OrgRole` and innate permissions (AC2, AC3, AC4)

**Checkpoint**: `list` is org-scoped for common users with bounded queries and zero N+1 on `org__project`.

---

## Phase 6: User Story 4 - Org-Scoped Object Actions & Anti-Enumeration (Priority: P1)

**Goal**: Enforce object-level `has_org_perm(channel.org, perm)` on `retrieve`, `update`, `partial_update`, and `destroy`, unify missing and unauthorized object responses to `404` (`{"detail": "Not found."}`), and enforce the self-only `user` rule across all write/delete actions.

**Independent Test**: Execute T03, T04, T05, T08, T09, T11, and T12 in `weni/internal/channel/tests.py` via `python manage.py test weni.internal.channel.tests`.

- [X] T015 [US4] Implement `ChannelPermission.has_object_permission` in `weni/internal/channel/permissions.py` (internal bypass, else check `request.user.has_org_perm(channel.org, CHANNEL_ACTION_PERMISSIONS[view.action])`, raising DRF `NotFound()` on denial with a comment explaining anti-enumeration)
- [X] T016 [US4] Add `_get_channel(self, request, uuid)` helper on `ChannelEndpoint` in `weni/internal/channel/views.py` (fetching `Channel` by `uuid`, raising DRF `NotFound()` when missing or invalid, and calling `self.check_object_permissions(request, channel)`) and refactor `retrieve`, `update`, `partial_update`, and `destroy` to use it
- [X] T017 [P] [US4] Add flow tests T03, T04, T05, T08, T09, T11, and T12 in `weni/internal/channel/tests.py` covering authorized object actions, unauthorized roles (Agents/Surveyors), cross-org anti-enumeration (`404` body identical to missing UUID), `user` email mismatch (`403` on `create`, `create_wac`, `update`, `partial_update`, `destroy`), `update`/`partial_update` without `user`, Viewers read/write matrix, and Customer Support role matrix (including innate `retrieve` per D-11), asserting persisted DB state is unchanged on all refusal paths (AC2, AC3, AC5)

**Checkpoint**: All 7 `ChannelEndpoint` actions enforce org-scoped authorization, anti-enumeration `404` responses, and self-only `user` validation.

---

## Phase 7: Polish, Verification & Release Metadata

**Purpose**: Release versioning, changelog documentation, and full lint/test verification.

- [X] T018 [P] Bump `weni-rp-apps` version from `2.13.2` to `2.14.0` (SemVer MINOR) in `pyproject.toml`
- [X] T019 [P] Add `2.14.0` Keep a Changelog entries (`Added`: org-scoped channel operations for common users including D-11 Customer Support `retrieve` note; `Changed`: unified `404` body `{"detail": "Not found."}` on missing channels for object actions) in `CHANGELOG.md`
- [ ] T020 Run `poetry run black --check --line-length=119 weni/internal/channel/` and `poetry run flake8 weni/internal/channel/` from repository root and fix any formatting or lint issues
- [ ] T021 Run `python manage.py test weni.internal.channel.tests` in the host `weni-ai/flows` test harness and confirm all migrated and new tests (T01–T17) pass with zero skipped permission checks

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: No dependencies — can start immediately (A1 check is a pre-merge gate).
- **Phase 2 (Foundational)**: BLOCKS all user stories (`T002` → `T003`, `T004`; `T004` → `T005`).
- **Phases 3–6 (User Stories 1–4)**: All depend on Phase 2 completion.
  - **US1 (Phase 3)**: Independent once Phase 2 is complete.
  - **US2 (Phase 4)**: Depends on `T002`, `T004`.
  - **US3 (Phase 5)**: Depends on `T002`, `T003`, `T004`.
  - **US4 (Phase 6)**: Depends on `T002`, `T004`.
- **Phase 7 (Polish & Release)**: Depends on Phases 3–6 completion (`T018` and `T019` can run in parallel; `T020` and `T021` run last).

### Parallel Opportunities

- **Phase 3 (US1)**: `T006`, `T007`, `T008` are independent test methods and can be authored in parallel.
- **Phase 7 (Polish)**: `T018` (`pyproject.toml`) and `T019` (`CHANGELOG.md`) touch different files and can run in parallel.
- **Across Stories**: Once Phase 2 finishes, US2 (`create`/`create_wac`), US3 (`list`), and US4 (object actions) touch distinct branches of `permissions.py` and `views.py` and can be implemented sequentially or split cleanly by action group.

---

## Parallel Example: Phase 7 Release Metadata

```bash
# Update release metadata in parallel:
Task: "Bump weni-rp-apps version from 2.13.2 to 2.14.0 in pyproject.toml"
Task: "Add 2.14.0 Keep a Changelog entries in CHANGELOG.md"
```

---

## Implementation Strategy

### MVP First (Phase 1 + Phase 2 + User Story 1)

1. Complete Phase 1 (verify A1/A3 assumptions).
2. Complete Phase 2 (`permissions.py`, `ChannelEndpoint` wiring, test harness migration).
3. Complete Phase 3 (US1: T01, T14, T17) and validate internal callers + anonymous rejection.

### Incremental Delivery

1. Add Phase 4 (US2: `create` & `create_wac`) → run T02, T10, T15, T16.
2. Add Phase 5 (US3: `list` scoping & N+1 fix) → run T06, T07, T13.
3. Add Phase 6 (US4: `retrieve`, `update`, `partial_update`, `destroy` & anti-enumeration) → run T03, T04, T05, T08, T09, T11, T12.
4. Complete Phase 7 (`pyproject.toml`, `CHANGELOG.md`, `black`, `flake8`, full `weni.internal.channel.tests` run).
