# HTTP API Contract: `ChannelEndpoint`

**Feature**: `001-channel-org-permissions`
**Date**: 2026-12-11
**Router**: `weni/internal/channel/urls.py` (`basename="channel"`, mounted at `channel/`)

## Authentication

- **Mechanism**: `InternalOIDCAuthentication` (OIDC Bearer token).
- **Unauthenticated requests**: Every endpoint and HTTP method rejects anonymous callers with `401 Unauthorized` and leaves persisted state unchanged.

## Authorization Classes of Caller

1. **Internal caller**: Authenticated user with permission `can_communicate_internally`. Full access to all actions; `user` field is not restricted to `request.user.email`.
2. **Common user**: Authenticated user without `can_communicate_internally`. Authorized per action using `request.user.has_org_perm(org, permission)` and restricted from acting on behalf of another user email.

## Endpoints & Responses

### 1. `POST /channel/` (`create`)
- **Required permission (common user)**: `channels.channel_claim` on `Project(project_uuid=body.org).org`.
- **Self-only rule (common user)**: If `body.user` is present and `!= request.user.email` → `403`.
- **Responses**:
  - `200 OK`: Channel created (`CreateChannelSerializer` payload).
  - `400 Bad Request`: Validation error (e.g., `user` absent when caller has permission in `org`, or claim form errors).
  - `401 Unauthorized`: Anonymous caller.
  - `403 Forbidden`:
    - `user` mismatch: `{"permission": ["Authenticated user must match payload user"]}`
    - Missing/unknown/malformed `org` or lacking `channels.channel_claim`: `{"permission": ["User lacks channels.channel_claim on this org"]}`

### 2. `POST /channel/create_wac/` (`create_wac`)
- **Required permission (common user)**: `channels.channel_claim` on `Project(project_uuid=body.org).org`.
- **Self-only rule (common user)**: If `body.user` is present and `!= request.user.email` → `403`.
- **Responses**:
  - `200 OK`: WAC channel created (`ChannelWACSerializer` payload).
  - `400 Bad Request`: Validation error (e.g., `user` absent, duplicate `phone_number_id`, missing `wa_verified_name`).
  - `401 Unauthorized`: Anonymous caller.
  - `403 Forbidden`:
    - `user` mismatch: `{"permission": ["Authenticated user must match payload user"]}`
    - Missing/unknown/malformed `org` or lacking `channels.channel_claim`: `{"permission": ["User lacks channels.channel_claim on this org"]}`

### 3. `GET /channel/` (`list`)
- **Query parameters**: `org` (optional project UUID), `channel_type` (optional), `exclude_wpp_demo` (optional `"true"`).
- **Required permission (common user)**: `channels.channel_list`.
- **Responses**:
  - `200 OK`: JSON array of `ChannelSerializer` objects (unpaginated, preserving existing contract).
    - Without `org`: filtered to orgs where `request.user` holds `channels.channel_list` (may be `[]`).
    - With `org`: filtered to that project's org (only when user holds `channels.channel_list` on it).
  - `401 Unauthorized`: Anonymous caller.
  - `403 Forbidden` (when `org` is provided and unknown, malformed, or user lacks `channels.channel_list`):
    - `{"permission": ["User lacks channels.channel_list on this org"]}`

### 4. `GET /channel/<uuid>/` (`retrieve`)
- **Required permission (common user)**: `channels.channel_read` on `channel.org` (innate global permission such as Customer Support passes across orgs per D-11).
- **Responses**:
  - `200 OK`: `ChannelSerializer` JSON object.
  - `401 Unauthorized`: Anonymous caller.
  - `404 Not Found`: `{"detail": "Not found."}` — identical for missing channel and unauthorized channel.

### 5. `PUT /channel/<uuid>/` (`update`) & `PATCH /channel/<uuid>/` (`partial_update`)
- **Required permission (common user)**: `channels.channel_update` on `channel.org`.
- **Self-only rule (common user)**: If `body.user` is present and `!= request.user.email` → `403`. If absent → allowed (leaves `modified_by` unchanged).
- **Responses**:
  - `200 OK`: Updated `ChannelSerializer` JSON object.
  - `400 Bad Request`: Validation error (`UpdateChannelSerializer`).
  - `401 Unauthorized`: Anonymous caller.
  - `403 Forbidden` (`user` mismatch): `{"permission": ["Authenticated user must match payload user"]}`.
  - `404 Not Found`: `{"detail": "Not found."}` — identical for missing channel and unauthorized channel.

### 6. `DELETE /channel/<uuid>/` (`destroy`)
- **Query parameters**: `user` (email of acting user).
- **Required permission (common user)**: `channels.channel_delete` on `channel.org`.
- **Self-only rule (common user)**: If `query_params.user` is present and `!= request.user.email` → `403`.
- **Responses**:
  - `200 OK`: Empty body; channel released (`is_active=False`) and delete event published.
  - `401 Unauthorized`: Anonymous caller.
  - `403 Forbidden` (`user` mismatch): `{"permission": ["Authenticated user must match payload user"]}`.
  - `404 Not Found`: `{"detail": "Not found."}` — identical for missing channel, unauthorized channel, or missing `user` (when authorized).

## Breaking / Behavioral Change Notes

- **404 response body unified for internal callers**: Missing channels on `retrieve`, `update`, and `partial_update` now return `{"detail": "Not found."}` (matching `destroy` and DRF `NotFound`), instead of an empty body. HTTP status `404` is unchanged.
- **No PII in denial responses**: All `403` and `404` payloads contain only static messages and permission codenames, never emails or personal data.
- **Versioning**: SemVer `MINOR` bump in `pyproject.toml` (`2.13.2` → `2.14.0`) and corresponding `CHANGELOG.md` entry (`Added` + `Changed`).
