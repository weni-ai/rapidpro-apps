# Data Model: Channel Operations for Org-Scoped Common Users

**Feature**: `001-channel-org-permissions`
**Date**: 2026-12-11
**Spec**: [spec.md](./spec.md)

## Persistence & Migration Impact

- **New models**: None.
- **Modified models**: None.
- **Migrations**: None. This feature changes only runtime authorization and queryset scoping in `weni-rp-apps` and is fully backward-compatible with the currently deployed `weni-ai/flows` schema.

## Existing Entities Referenced

### `Channel` (`temba.channels.models.Channel`)
- **Key fields used**:
  - `uuid`: Public lookup identifier for object actions (`retrieve`, `update`, `partial_update`, `destroy`).
  - `org` (`ForeignKey` to `temba.orgs.models.Org`): Authoritative tenant scope. Object-level authorization ALWAYS checks `channel.org` from the database, never client-supplied input.
  - `is_active`: Mutated to `False` on `destroy` via `channel.release(user)`.
  - `created_by`, `modified_by` (`ForeignKey` to `User`): Recorded on `create`, `create_wac`, `update`, `partial_update`.
- **Relationships**:
  - `channel.org.project`: Accessed per row in `ChannelSerializer.to_representation`; preloaded via `select_related("org__project")` in `ChannelEndpoint.get_queryset()`.

### `Project` (`weni.internal.models.Project`)
- **Key fields used**:
  - `project_uuid` (`UUIDField`): External identifier passed by callers as the `org` parameter in request body (`create`, `create_wac`) or query string (`list?org=<uuid>`).
  - `org` (`OneToOneField` to `temba.orgs.models.Org`): Resolved target org for `request.user.has_org_perm(project.org, permission)`.

### `User` (`django.contrib.auth.models.User`, extended by RapidPro)
- **Key fields / methods used**:
  - `is_authenticated`, `is_anonymous`, `is_superuser`: Authentication and superuser checks.
  - `email`: Compared against caller-supplied `user` field for non-internal callers (D-05).
  - `user_permissions`: Checked for codename `can_communicate_internally` via `CanCommunicateInternally`.
  - `has_perm(permission)`: Checks global/innate Django permissions (e.g., `Customer Support` holding `channels.channel_read`).
  - `has_org_perm(org, permission)`: RapidPro method (`_user_has_org_perm`) verifying whether the user holds `permission` in `org`.

### `OrgRole` (`temba.orgs.models.OrgRole`) & `Group` (`django.contrib.auth.models.Group`)
- **Roles**: `ADMINISTRATOR` (`Administrators`), `EDITOR` (`Editors`), `VIEWER` (`Viewers`), `AGENT` (`Agents`), `SURVEYOR` (`Surveyors`).
- **Methods used**:
  - `role.group_name`: Matched against `Group.objects.filter(permissions__content_type__app_label=..., permissions__codename=...)`.
  - `role.get_orgs(user)`: Returns the queryset of `Org` instances where `user` holds that role.

## Domain Constants & Authorization Mapping

### `CHANNEL_ACTION_PERMISSIONS` (`weni/internal/channel/permissions.py`)

| ViewSet Action | RapidPro Permission Codename | Scope Source |
|---|---|---|
| `create` | `channels.channel_claim` | Request body `org` → `Project.project_uuid` → `project.org` |
| `create_wac` | `channels.channel_claim` | Request body `org` → `Project.project_uuid` → `project.org` |
| `list` | `channels.channel_list` | Query param `org` → `project.org` (if present); otherwise `channels_visible_to(user, perm)` |
| `retrieve` | `channels.channel_read` | Persisted `channel.org` |
| `update` | `channels.channel_update` | Persisted `channel.org` |
| `partial_update` | `channels.channel_update` | Persisted `channel.org` |
| `destroy` | `channels.channel_delete` | Persisted `channel.org` |
| *(any other action)* | *(none — denied by default)* | N/A |

## Validation & Authorization Rules

1. **Authentication first**: Anonymous users are rejected (`401`) before inspecting `user_permissions`.
2. **Internal bypass**: Users with `can_communicate_internally` pass both `has_permission` and `has_object_permission` unconditionally (preserving existing internal behavior).
3. **Self-only `user` parameter (common users)**:
   - On `create`, `create_wac`, `update`, `partial_update`: `request.data.get("user")` (when `request.data` is a `Mapping`).
   - On `destroy`: `request.query_params.get("user")`.
   - If present (`is not None`) and not equal to `request.user.email`: reject with `403`.
4. **Org resolution (common users)**:
   - On `create` and `create_wac`: `org` from body is required to resolve a `Project`; missing, unknown, or malformed UUID → `403`.
   - On `list` with `org` query param: unknown or malformed UUID → `403`.
   - On `list` without `org`: queryset filtered by `channels_visible_to(request.user, "channels.channel_list")`.
5. **Object scope (common users)**:
   - `retrieve`, `update`, `partial_update`, `destroy`: load channel by `uuid` (missing → `404`), then check `request.user.has_org_perm(channel.org, perm)` (false → `404` with identical body).
