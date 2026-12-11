from collections.abc import Mapping

from django.contrib.auth.models import Group
from django.core import exceptions as django_exceptions
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission

from temba.channels.models import Channel
from temba.orgs.models import OrgRole
from weni.internal.models import Project
from weni.internal.permissions import CanCommunicateInternally

CHANNEL_ACTION_PERMISSIONS = {
    "create": "channels.channel_claim",
    "create_wac": "channels.channel_claim",
    "list": "channels.channel_list",
    "retrieve": "channels.channel_read",
    "update": "channels.channel_update",
    "partial_update": "channels.channel_update",
    "destroy": "channels.channel_delete",
}

USER_BODY_ACTIONS = frozenset({"create", "create_wac", "update", "partial_update"})
ORG_BODY_ACTIONS = frozenset({"create", "create_wac"})


def _get_body_field(request, key):
    if isinstance(request.data, Mapping):
        return request.data.get(key)
    return None


def _resolve_project(org_uuid):
    if not org_uuid:
        return None
    try:
        return Project.objects.get(project_uuid=org_uuid)
    except (Project.DoesNotExist, django_exceptions.ValidationError, ValueError, TypeError):
        return None


def channels_visible_to(user, permission):
    if not user or user.is_anonymous:
        return Channel.objects.none()

    if user.is_superuser or user.has_perm(permission):
        return Channel.objects.all()

    app_label, codename = permission.split(".", 1)
    matched_group_names = set(
        Group.objects.filter(
            name__in=[role.group_name for role in OrgRole],
            permissions__content_type__app_label=app_label,
            permissions__codename=codename,
        ).values_list("name", flat=True)
    )

    org_ids = set()
    for role in OrgRole:
        if role.group_name in matched_group_names:
            org_ids.update(role.get_orgs(user).values_list("id", flat=True))

    if not org_ids:
        return Channel.objects.none()

    return Channel.objects.filter(org_id__in=org_ids)


class ChannelPermission(BasePermission):
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False

        if CanCommunicateInternally().has_permission(request, view):
            return True

        permission = CHANNEL_ACTION_PERMISSIONS.get(view.action)
        if permission is None:
            return False

        if view.action == "destroy":
            payload_user = request.query_params.get("user")
        elif view.action in USER_BODY_ACTIONS:
            payload_user = _get_body_field(request, "user")
        else:
            payload_user = None

        if payload_user is not None and payload_user != request.user.email:
            raise PermissionDenied(detail={"permission": ["Authenticated user must match payload user"]})

        if view.action in ORG_BODY_ACTIONS:
            org_uuid = _get_body_field(request, "org")
            project = _resolve_project(org_uuid)
            if project is None or not request.user.has_org_perm(project.org, permission):
                raise PermissionDenied(detail={"permission": [f"User lacks {permission} on this org"]})
        elif view.action == "list":
            org_uuid = request.query_params.get("org")
            if org_uuid is not None:
                project = _resolve_project(org_uuid)
                if project is None or not request.user.has_org_perm(project.org, permission):
                    raise PermissionDenied(detail={"permission": [f"User lacks {permission} on this org"]})

        return True

    def has_object_permission(self, request, view, obj):
        if CanCommunicateInternally().has_permission(request, view):
            return True

        permission = CHANNEL_ACTION_PERMISSIONS.get(view.action)
        if permission is None:
            return False

        if not request.user.has_org_perm(obj.org, permission):
            # Return 404 instead of 403 to prevent cross-org channel UUID enumeration
            raise NotFound()

        return True
