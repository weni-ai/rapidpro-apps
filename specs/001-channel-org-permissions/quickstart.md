# Quickstart & Validation Guide: Channel Operations for Org-Scoped Common Users

**Feature**: `001-channel-org-permissions`
**Date**: 2026-12-11
**References**: [spec.md](./spec.md) | [data-model.md](./data-model.md) | [contracts/channel-endpoint.md](./contracts/channel-endpoint.md)

## Prerequisites

- Python `>=3.10,<3.13` with Poetry (`poetry install`) in `rapidpro-apps`.
- Local `weni-ai/flows` (RapidPro) checkout configured with its test database and `weni-rp-apps` installed in editable mode (because `weni-rp-apps` has no standalone `manage.py`).
- Pre-merge gate (Assumption A1): verify `_user_has_org_perm`, `OrgRole`, and `GROUP_PERMISSIONS` against `weni-ai/flows` commit `1e51a6cfa`.

## 1. Lint & Formatting Checks (in `rapidpro-apps`)

Run formatting and static lint checks from the `rapidpro-apps` repository root:

```bash
poetry run black --check --line-length=119 weni/internal/channel/
poetry run flake8 weni/internal/channel/
```

**Expected outcome**: Zero formatting diffs and zero `flake8` errors.

## 2. Static Permission Guard Check (AC8 / T17)

Confirm `IsAuthenticated` and `AllowAny` are absent from `weni/internal/channel/views.py` and `weni/internal/channel/permissions.py`, and that `ChannelEndpoint.permission_classes` declares `[ChannelPermission]` without any module-level override in `weni/internal/channel/tests.py`.

**Expected outcome**:
- No `IsAuthenticated` or `AllowAny` references in `weni/internal/channel/`.
- No `permission_classes = []` assignment on `ChannelEndpoint` in `weni/internal/channel/tests.py`.

## 3. Run the Channel Test Suite (in host `weni-ai/flows`)

Execute the full `weni.internal.channel.tests` suite through the host RapidPro Django test harness:

```bash
# From the weni-ai/flows repository root
python manage.py test weni.internal.channel.tests
```

**Expected outcome**: All existing (migrated to `force_authenticate` with an internal user) and new tests (T01–T17) pass with zero skipped permission checks.

## 4. End-to-End Validation Matrix

Verify the suite covers every acceptance criterion defined in [spec.md](./spec.md) and [contracts/channel-endpoint.md](./contracts/channel-endpoint.md):

| Validation Scenario | Test IDs | Expected Result |
|---|---|---|
| Internal service retains full access on all 7 actions | T01 | 200 on valid requests (with or without `user` matching caller) |
| Common user with org permission executes `create`, `create_wac`, `list`, `retrieve`, `update`, `partial_update`, `destroy` | T02, T03, T09, T15 | 200, expected persistence changes, no unintended role elevation |
| Common user without org permission (Agents / Surveyors) or targeting another org | T04, T05, T07, T16 | `create`/`create_wac`/`list?org` → 403 `{"permission": [...]}`; object actions → 404 `{"detail": "Not found."}`; DB unchanged |
| `list` without `org` filters strictly by `channels.channel_list` | T06, T13 | Returns only channels of authorized orgs; `channels_visible_to` matches `has_org_perm` parity across all roles and innate permissions |
| Self-only `user` rule | T08, T10 | Different `user` email → 403 and DB unchanged; absent `user` on `create`/`create_wac` → 400 |
| Role-specific matrices (Viewers, Customer Support) | T11, T12 | Viewers: read 200 / write 404; Customer Support: `retrieve` 200 across orgs (D-11), `list` empty, `list?org` 403, write 404 |
| Anonymous rejection on every action | T14 | 401 on all 7 actions; DB unchanged |
| No `IsAuthenticated` / `AllowAny` on `ChannelEndpoint` | T17 | Assertion passes |

## 5. Release Metadata Verification

Before tagging/releasing `weni-rp-apps`:
- Confirm `pyproject.toml` version is bumped as SemVer MINOR (`2.13.2` → `2.14.0`).
- Confirm `CHANGELOG.md` includes `Added` (org-scoped channel operations for common users, including D-11 Customer Support `retrieve` note) and `Changed` (unified 404 body on missing channels).
- Confirm PR diff size is below 2,000 changed lines (Constitution I).
