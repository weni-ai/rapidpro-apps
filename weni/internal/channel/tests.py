import json
from abc import ABC, abstractmethod
from unittest.mock import patch
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate
from rest_framework import status

from django.contrib.auth.models import Group, Permission, User
from django.urls import reverse
from django.utils.http import urlencode
from django.contrib.contenttypes.models import ContentType

from temba.orgs.models import OrgRole
from temba.channels.models import Channel
from temba.channels.types import TYPES
from temba.tests import TembaTest
from weni.internal.models import Project

from .permissions import ChannelPermission, channels_visible_to
from .views import AvailableChannels, ChannelEndpoint


def _grant_internal_permission(user):
    content_type = ContentType.objects.get_for_model(User)
    permission, _ = Permission.objects.get_or_create(
        codename="can_communicate_internally",
        content_type=content_type,
        defaults={"name": "can communicate internally"},
    )
    user.user_permissions.add(permission)
    return user


class TembaRequestMixin(ABC):
    def _get_api_client(self, user=None):
        client = APIClient()
        if user is None:
            user = getattr(self, "_internal_test_user", None)
            if user is None:
                user, _ = User.objects.get_or_create(
                    username="internal-service@weni.ai",
                    defaults={"email": "internal-service@weni.ai"},
                )
                _grant_internal_permission(user)
                self._internal_test_user = user
        client.force_authenticate(user=user)
        return client

    def reverse(self, viewname, kwargs=None, query_params=None):
        url = reverse(viewname, kwargs=kwargs)

        if query_params:
            return "%s?%s" % (url, urlencode(query_params))
        else:
            return url

    def request_get(self, **query_params):
        url = self.reverse(self.get_url_namespace(), query_params=query_params)
        return self._get_api_client().get(url)

    def request_detail(self, uuid):
        url = self.reverse(self.get_url_namespace(), kwargs={"uuid": uuid})
        return self._get_api_client().get(url)

    def request_post(self, data):
        url = reverse(self.get_url_namespace())
        return self._get_api_client().post(
            url,
            data=json.dumps(data),
            content_type="application/json",
        )

    def request_delete(self, uuid, **query_params):
        url = self.reverse(self.get_url_namespace(), kwargs={"uuid": uuid}, query_params=query_params)
        return self._get_api_client().delete(url)

    def request_put(self, uuid, data):
        url = self.reverse(self.get_url_namespace(), kwargs={"uuid": uuid})
        return self._get_api_client().put(
            url,
            data=json.dumps(data),
            content_type="application/json",
        )

    def request_patch(self, uuid, data):
        url = self.reverse(self.get_url_namespace(), kwargs={"uuid": uuid})
        return self._get_api_client().patch(
            url,
            data=json.dumps(data),
            content_type="application/json",
        )

    @abstractmethod
    def get_url_namespace(self):
        ...


class CreateWACServiceTest(TembaTest, TembaRequestMixin):
    def setUp(self):
        self.user = User.objects.create_user(username="fake@weni.ai", password="123", email="fake@weni.ai")
        self.project = Project.objects.create(
            name="Weni",
            timezone="America/Sao_Paulo",
            created_by=self.user,
            modified_by=self.user,
        )
        self.project.add_user(self.user, OrgRole.ADMINISTRATOR)

        self.config = {
            "wa_number": "5561995743921",
            "wa_verified_name": "Weni Test",
            "wa_waba_id": "2433443436435435",
            "wa_currency": "USD",
            "wa_business_id": "3443243234254322",
            "wa_message_template_namespace": "6b186dea_ds6d_44s2_b9xd_de87a12212e5",
        }

        super().setUp()

    @patch("temba.channels.types.whatsapp_cloud.type.WhatsAppCloudType.activate")
    def test_create_whatsapp_cloud_channel(self, mock):
        mock.return_value = None

        phone_number_id = "5426423432"

        payload = {
            "org": str(self.project.project_uuid),
            "user": self.user.email,
            "phone_number_id": phone_number_id,
            "config": self.config,
        }

        channel = self.request_post(data=payload).json()

        self.assertTrue("uuid" in channel)
        self.assertEqual(channel.get("name"), self.config.get("wa_verified_name"))
        self.assertEqual(channel.get("config"), self.config)
        self.assertEqual(channel.get("address"), phone_number_id)

    @patch("temba.channels.types.whatsapp_cloud.type.WhatsAppCloudType.activate")
    def test_create_whatsapp_cloud_channel_invalid_address(self, mock):
        mock.return_value = None

        phone_number_id = "5426423432"

        payload = {
            "org": str(self.project.project_uuid),
            "user": self.user.email,
            "phone_number_id": phone_number_id,
            "config": self.config,
        }

        self.request_post(data=payload)

        channel = self.request_post(data=payload)

        self.assertEqual(channel.status_code, 400)
        self.assertEqual(
            channel.json().get("phone_number_id").get("error_type"),
            "WhatsApp.config.error.channel_already_exists",
        )

    def get_url_namespace(self):
        return "channel-create-wac"


class ReleaseChannelTestCase(TembaTest, TembaRequestMixin):
    def setUp(self):
        self.org_user = User.objects.create_user(username="testuser", password="123", email="test@weni.ai")
        self.my_org = Project.objects.create(
            name="Weni",
            timezone="Africa/Kigali",
            created_by=self.org_user,
            modified_by=self.org_user,
        )

        super().setUp()
        self.channel_obj = Channel.create(self.my_org.org, self.org_user, None, "WWC", "Test WWC")

    def test_released_channel_is_active_equal_to_false(self):
        response = self.request_delete(uuid=str(self.channel_obj.uuid), user=self.org_user.email)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Channel.objects.get(id=self.channel_obj.id).is_active)

    def get_url_namespace(self):
        return "channel-detail"


class CreateChannelTestCase(TembaTest, TembaRequestMixin):
    def setUp(self):
        self.org_user = User.objects.create_user(username="fake@weni.ai", password="123", email="fake@weni.ai")
        self.project = Project.objects.create(
            name="Weni",
            timezone="America/Sao_Paulo",
            created_by=self.org_user,
            modified_by=self.org_user,
        )
        self.project.add_user(self.org_user, OrgRole.ADMINISTRATOR)

        super().setUp()

    def test_create_weni_web_chat_channel(self):
        payload = {
            "user": self.org_user.email,
            "org": str(self.project.project_uuid),
            "data": {"name": "test", "base_url": "https://weni.ai"},
            "channeltype_code": "WWC",
        }

        response = self.request_post(data=payload).json()

        channel = Channel.objects.get(uuid=response.get("uuid"))
        self.assertEqual(channel.address, response.get("address"))
        self.assertEqual(channel.name, response.get("name"))
        self.assertEqual(channel.config.get("base_url"), "https://weni.ai")
        self.assertEqual(channel.org, self.project.org)
        self.assertEqual(channel.created_by, self.org_user)
        self.assertEqual(channel.modified_by, self.org_user)
        self.assertEqual(channel.channel_type, "WWC")

    def get_url_namespace(self):
        return "channel-list"


class RetrieveChannelTestCase(TembaTest, TembaRequestMixin):
    def setUp(self):
        self.user = User.objects.create_user(username="fake@weni.ai", password="123", email="fake@weni.ai")
        self.project = Project.objects.create(
            name="Weni",
            timezone="America/Sao_Paulo",
            created_by=self.user,
            modified_by=self.user,
        )

        super().setUp()

        self.channel_obj = Channel.create(
            self.project.org,
            self.user,
            None,
            "WWC",
            "Test WWC",
            "test",
            {"fake_key": "fake_value"},
        )

    def test_channel_retrieve_returned_fields(self):
        response = self.request_detail(uuid=str(self.channel_obj.uuid)).json()

        self.assertEqual(response.get("name"), self.channel_obj.name)
        self.assertEqual(response.get("address"), self.channel_obj.address)
        self.assertEqual(response.get("config"), self.channel_obj.config)

    def get_url_namespace(self):
        return "channel-detail"


class UpdateChannelTestCase(TembaTest, TembaRequestMixin):
    def setUp(self):
        self.user = User.objects.create_user(username="fake@weni.ai", password="123", email="fake@weni.ai")
        self.project = Project.objects.create(
            name="Weni",
            timezone="America/Sao_Paulo",
            created_by=self.user,
            modified_by=self.user,
        )

        super().setUp()

        self.channel_obj = Channel.create(
            self.project.org,
            self.user,
            None,
            "WWC",
            "Test WWC",
            "test",
            {"fake_key": "fake_value"},
        )

    @patch("weni.internal.channel.views.publish_channel_event")
    def test_patch_updates_name_and_merges_config(self, mock_publish):
        response = self.request_patch(
            uuid=str(self.channel_obj.uuid),
            data={"name": "Renamed", "config": {"extra": "1"}, "user": self.user.email},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        channel = Channel.objects.get(id=self.channel_obj.id)

        self.assertEqual(channel.name, "Renamed")
        self.assertEqual(channel.address, "test")
        self.assertEqual(channel.config, {"fake_key": "fake_value", "extra": "1"})
        self.assertEqual(channel.channel_type, "WWC")
        self.assertEqual(channel.modified_by, self.user)
        self.assertEqual(body.get("name"), "Renamed")
        self.assertEqual(body.get("config"), {"fake_key": "fake_value", "extra": "1"})
        mock_publish.assert_called_once_with(channel, action="UPDATE")

    @patch("weni.internal.channel.views.publish_channel_event")
    def test_put_replaces_config(self, mock_publish):
        response = self.request_put(
            uuid=str(self.channel_obj.uuid),
            data={"name": "Replaced", "address": "new-address", "config": {"only": "this"}},
        )

        self.assertEqual(response.status_code, 200)
        channel = Channel.objects.get(id=self.channel_obj.id)

        self.assertEqual(channel.name, "Replaced")
        self.assertEqual(channel.address, "new-address")
        self.assertEqual(channel.config, {"only": "this"})
        self.assertEqual(channel.channel_type, "WWC")
        mock_publish.assert_called_once_with(channel, action="UPDATE")

    def test_put_requires_name_address_and_config(self):
        response = self.request_put(uuid=str(self.channel_obj.uuid), data={"name": "Only name"})

        self.assertEqual(response.status_code, 400)
        channel = Channel.objects.get(id=self.channel_obj.id)
        self.assertEqual(channel.name, "Test WWC")

    def test_patch_requires_a_writable_field(self):
        response = self.request_patch(uuid=str(self.channel_obj.uuid), data={"user": self.user.email})

        self.assertEqual(response.status_code, 400)

    def test_patch_rejects_non_object_config(self):
        response = self.request_patch(uuid=str(self.channel_obj.uuid), data={"config": ["not", "an", "object"]})

        self.assertEqual(response.status_code, 400)
        channel = Channel.objects.get(id=self.channel_obj.id)
        self.assertEqual(channel.config, {"fake_key": "fake_value"})

    def test_update_missing_channel_returns_404(self):
        response = self.request_patch(
            uuid="00000000-0000-4000-8000-000000000000",
            data={"name": "Missing"},
        )

        self.assertEqual(response.status_code, 404)

    def get_url_namespace(self):
        return "channel-detail"


class ListChannelTestCase(TembaTest, TembaRequestMixin):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="testuseradmin",
            password="123",
            email="test@weni.ai",
            is_superuser=True,
        )
        self.user = User.objects.create_user(username="fake@weni.ai", password="123", email="fake@weni.ai")
        self.projects = [
            Project.objects.create(
                name=f"Org {project}",
                timezone="America/Sao_Paulo",
                created_by=self.user,
                modified_by=self.user,
            )
            for project in range(2)
        ]

        for channel in range(6):
            Channel.create(
                self.projects[0] if channel % 2 == 0 else self.projects[1],
                self.user,
                None,
                "WWC" if channel % 2 == 0 else "VK",
                f"Test {channel}",
                "test",
                {},
            )

        super().setUp()

    def test_list_all_channels(self):
        response = self.request_get().json()
        self.assertEqual(len(response), 7)

    def test_list_channels_filtered_by_type(self):
        response = self.request_get(channel_type="WWC").json()
        self.assertEqual(len(response), 3)

    def test_list_channels_filtered_by_org_uuid(self):
        org_uuid = str(self.projects[0].project_uuid)

        response = self.request_get(org=org_uuid).json()

        self.assertEqual(len(response), 3)

        channel = Channel.objects.get(uuid=response[0].get("uuid"))

        self.assertEqual(channel.org, self.projects[0].org)

    def get_url_namespace(self):
        return "channel-list"


class ChannelEndpointPermissionsTestCase(TembaTest):
    MISSING_UUID = "00000000-0000-4000-8000-000000000000"

    def setUp(self):
        super().setUp()
        self.internal_user = User.objects.create_user(
            username="internal@weni.ai", password="123", email="internal@weni.ai"
        )
        _grant_internal_permission(self.internal_user)

        self.owner = User.objects.create_user(username="owner@weni.ai", password="123", email="owner@weni.ai")
        self.project_a = Project.objects.create(
            name="Org A",
            timezone="America/Sao_Paulo",
            created_by=self.owner,
            modified_by=self.owner,
        )
        self.project_b = Project.objects.create(
            name="Org B",
            timezone="America/Sao_Paulo",
            created_by=self.owner,
            modified_by=self.owner,
        )

        self.channel_a = Channel.create(
            self.project_a.org,
            self.owner,
            None,
            "WWC",
            "Channel A",
            "addr-a",
            {"key": "a"},
        )
        self.channel_b = Channel.create(
            self.project_b.org,
            self.owner,
            None,
            "WWC",
            "Channel B",
            "addr-b",
            {"key": "b"},
        )

        self.wac_config = {
            "wa_number": "5561995743921",
            "wa_verified_name": "Weni WAC",
            "wa_waba_id": "2433443436435435",
            "wa_currency": "USD",
            "wa_business_id": "3443243234254322",
            "wa_message_template_namespace": "6b186dea_ds6d_44s2_b9xd_de87a12212e5",
        }

    def _client_for(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def _create_user_with_role(self, email, project=None, role=None):
        user = User.objects.create_user(username=email, password="123", email=email)
        if project is not None and role is not None:
            project.add_user(user, role)
        return user

    def _list_url(self, **query_params):
        url = reverse("channel-list")
        if query_params:
            return f"{url}?{urlencode(query_params)}"
        return url

    def _detail_url(self, uuid, **query_params):
        url = reverse("channel-detail", kwargs={"uuid": uuid})
        if query_params:
            return f"{url}?{urlencode(query_params)}"
        return url

    def _create_wac_url(self):
        return reverse("channel-create-wac")

    def _create_payload(self, project, user_email):
        payload = {
            "org": str(project.project_uuid),
            "data": {"name": "New WWC", "base_url": "https://weni.ai"},
            "channeltype_code": "WWC",
        }
        if user_email is not None:
            payload["user"] = user_email
        return payload

    def _create_wac_payload(self, project, user_email, phone_number_id="5426423432"):
        payload = {
            "org": str(project.project_uuid),
            "phone_number_id": phone_number_id,
            "config": self.wac_config,
        }
        if user_email is not None:
            payload["user"] = user_email
        return payload

    @patch("weni.internal.channel.views.publish_channel_event")
    @patch("temba.channels.types.whatsapp_cloud.type.WhatsAppCloudType.activate", return_value=None)
    def test_t01_internal_user_succeeds_on_all_actions(self, _mock_wac, _mock_publish):
        client = self._client_for(self.internal_user)

        create_res = client.post(
            self._list_url(),
            data=json.dumps(self._create_payload(self.project_a, self.owner.email)),
            content_type="application/json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_200_OK)

        wac_res = client.post(
            self._create_wac_url(),
            data=json.dumps(self._create_wac_payload(self.project_a, self.owner.email, "111222333")),
            content_type="application/json",
        )
        self.assertEqual(wac_res.status_code, status.HTTP_200_OK)

        list_res = client.get(self._list_url())
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)

        retrieve_res = client.get(self._detail_url(self.channel_a.uuid))
        self.assertEqual(retrieve_res.status_code, status.HTTP_200_OK)

        put_res = client.put(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps({"name": "Updated", "address": "addr-2", "config": {"k": "v"}, "user": self.owner.email}),
            content_type="application/json",
        )
        self.assertEqual(put_res.status_code, status.HTTP_200_OK)

        patch_res = client.patch(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps({"name": "Patched", "user": self.owner.email}),
            content_type="application/json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)

        delete_res = client.delete(self._detail_url(self.channel_a.uuid, user=self.owner.email))
        self.assertEqual(delete_res.status_code, status.HTTP_200_OK)
        self.assertFalse(Channel.objects.get(id=self.channel_a.id).is_active)

    @patch("weni.internal.channel.views.publish_channel_event")
    @patch("temba.channels.types.whatsapp_cloud.type.WhatsAppCloudType.activate", return_value=None)
    def test_t02_common_user_with_channel_claim_creates_channels(self, _mock_wac, _mock_publish):
        admin_user = self._create_user_with_role("admin_a@weni.ai", self.project_a, OrgRole.ADMINISTRATOR)
        client = self._client_for(admin_user)

        create_res = client.post(
            self._list_url(),
            data=json.dumps(self._create_payload(self.project_a, admin_user.email)),
            content_type="application/json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_200_OK)
        created = Channel.objects.get(uuid=create_res.json()["uuid"])
        self.assertEqual(created.created_by, admin_user)

        wac_res = client.post(
            self._create_wac_url(),
            data=json.dumps(self._create_wac_payload(self.project_a, admin_user.email, "444555666")),
            content_type="application/json",
        )
        self.assertEqual(wac_res.status_code, status.HTTP_200_OK)
        wac_created = Channel.objects.get(uuid=wac_res.json()["uuid"])
        self.assertEqual(wac_created.created_by, admin_user)

    @patch("weni.internal.channel.views.publish_channel_event")
    def test_t03_common_user_with_org_perms_executes_object_actions(self, _mock_publish):
        admin_user = self._create_user_with_role("admin_obj@weni.ai", self.project_a, OrgRole.ADMINISTRATOR)
        client = self._client_for(admin_user)

        retrieve_res = client.get(self._detail_url(self.channel_a.uuid))
        self.assertEqual(retrieve_res.status_code, status.HTTP_200_OK)

        put_res = client.put(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps(
                {"name": "Put Name", "address": "put-addr", "config": {"p": "1"}, "user": admin_user.email}
            ),
            content_type="application/json",
        )
        self.assertEqual(put_res.status_code, status.HTTP_200_OK)
        self.channel_a.refresh_from_db()
        self.assertEqual(self.channel_a.name, "Put Name")
        self.assertEqual(self.channel_a.modified_by, admin_user)

        patch_res = client.patch(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps({"name": "Patch Name", "user": admin_user.email}),
            content_type="application/json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.channel_a.refresh_from_db()
        self.assertEqual(self.channel_a.name, "Patch Name")

        delete_res = client.delete(self._detail_url(self.channel_a.uuid, user=admin_user.email))
        self.assertEqual(delete_res.status_code, status.HTTP_200_OK)
        self.channel_a.refresh_from_db()
        self.assertFalse(self.channel_a.is_active)

    def test_t04_unauthorized_roles_agent_and_surveyor_rejected(self):
        for role in (OrgRole.AGENT, OrgRole.SURVEYOR):
            user = self._create_user_with_role(f"{role.name.lower()}@weni.ai", self.project_a, role)
            client = self._client_for(user)
            initial_count = Channel.objects.count()

            self.assertEqual(
                client.post(
                    self._list_url(),
                    data=json.dumps(self._create_payload(self.project_a, user.email)),
                    content_type="application/json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                client.post(
                    self._create_wac_url(),
                    data=json.dumps(self._create_wac_payload(self.project_a, user.email, "777888999")),
                    content_type="application/json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                client.get(self._list_url(org=str(self.project_a.project_uuid))).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(client.get(self._detail_url(self.channel_a.uuid)).status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(
                client.put(
                    self._detail_url(self.channel_a.uuid),
                    data=json.dumps({"name": "X", "address": "a", "config": {}, "user": user.email}),
                    content_type="application/json",
                ).status_code,
                status.HTTP_404_NOT_FOUND,
            )
            self.assertEqual(
                client.patch(
                    self._detail_url(self.channel_a.uuid),
                    data=json.dumps({"name": "X", "user": user.email}),
                    content_type="application/json",
                ).status_code,
                status.HTTP_404_NOT_FOUND,
            )
            self.assertEqual(
                client.delete(self._detail_url(self.channel_a.uuid, user=user.email)).status_code,
                status.HTTP_404_NOT_FOUND,
            )

            self.assertEqual(Channel.objects.count(), initial_count)
            self.channel_a.refresh_from_db()
            self.assertEqual(self.channel_a.name, "Channel A")
            self.assertTrue(self.channel_a.is_active)

    def test_t05_cross_org_anti_enumeration_matches_missing_uuid(self):
        admin_a = self._create_user_with_role("admin_only_a@weni.ai", self.project_a, OrgRole.ADMINISTRATOR)
        client = self._client_for(admin_a)

        missing_get = client.get(self._detail_url(self.MISSING_UUID))
        cross_get = client.get(self._detail_url(self.channel_b.uuid))
        self.assertEqual(missing_get.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(cross_get.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(cross_get.json(), missing_get.json())
        self.assertEqual(cross_get.json(), {"detail": "Not found."})

        missing_put = client.put(
            self._detail_url(self.MISSING_UUID),
            data=json.dumps({"name": "X", "address": "a", "config": {}, "user": admin_a.email}),
            content_type="application/json",
        )
        cross_put = client.put(
            self._detail_url(self.channel_b.uuid),
            data=json.dumps({"name": "X", "address": "a", "config": {}, "user": admin_a.email}),
            content_type="application/json",
        )
        self.assertEqual(cross_put.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(cross_put.json(), missing_put.json())

        missing_patch = client.patch(
            self._detail_url(self.MISSING_UUID),
            data=json.dumps({"name": "X", "user": admin_a.email}),
            content_type="application/json",
        )
        cross_patch = client.patch(
            self._detail_url(self.channel_b.uuid),
            data=json.dumps({"name": "X", "user": admin_a.email}),
            content_type="application/json",
        )
        self.assertEqual(cross_patch.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(cross_patch.json(), missing_patch.json())

        missing_del = client.delete(self._detail_url(self.MISSING_UUID, user=admin_a.email))
        cross_del = client.delete(self._detail_url(self.channel_b.uuid, user=admin_a.email))
        self.assertEqual(cross_del.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(cross_del.json(), missing_del.json())

        self.channel_b.refresh_from_db()
        self.assertEqual(self.channel_b.name, "Channel B")
        self.assertTrue(self.channel_b.is_active)

    def test_t06_list_without_org_scopes_to_authorized_orgs(self):
        viewer_a = self._create_user_with_role("viewer_a@weni.ai", self.project_a, OrgRole.VIEWER)
        client = self._client_for(viewer_a)

        res = client.get(self._list_url())
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        uuids = {item["uuid"] for item in res.json()}
        self.assertIn(str(self.channel_a.uuid), uuids)
        self.assertNotIn(str(self.channel_b.uuid), uuids)

    def test_t07_list_with_org_unauthorized_and_unknown_return_identical_403(self):
        viewer_a = self._create_user_with_role("viewer_list@weni.ai", self.project_a, OrgRole.VIEWER)
        client = self._client_for(viewer_a)

        unauth_res = client.get(self._list_url(org=str(self.project_b.project_uuid)))
        unknown_res = client.get(self._list_url(org=self.MISSING_UUID))

        self.assertEqual(unauth_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(unknown_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(unauth_res.json(), unknown_res.json())
        self.assertEqual(unauth_res.json(), {"permission": ["User lacks channels.channel_list on this org"]})

    def test_t08_user_email_mismatch_returns_403_on_write_and_delete_actions(self):
        admin_a = self._create_user_with_role("admin_mismatch@weni.ai", self.project_a, OrgRole.ADMINISTRATOR)
        client = self._client_for(admin_a)
        expected = {"permission": ["Authenticated user must match payload user"]}
        initial_count = Channel.objects.count()

        res_create = client.post(
            self._list_url(),
            data=json.dumps(self._create_payload(self.project_a, self.owner.email)),
            content_type="application/json",
        )
        self.assertEqual(res_create.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res_create.json(), expected)

        res_wac = client.post(
            self._create_wac_url(),
            data=json.dumps(self._create_wac_payload(self.project_a, self.owner.email, "222333444")),
            content_type="application/json",
        )
        self.assertEqual(res_wac.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res_wac.json(), expected)

        res_put = client.put(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps({"name": "X", "address": "a", "config": {}, "user": self.owner.email}),
            content_type="application/json",
        )
        self.assertEqual(res_put.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res_put.json(), expected)

        res_patch = client.patch(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps({"name": "X", "user": self.owner.email}),
            content_type="application/json",
        )
        self.assertEqual(res_patch.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res_patch.json(), expected)

        res_delete = client.delete(self._detail_url(self.channel_a.uuid, user=self.owner.email))
        self.assertEqual(res_delete.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res_delete.json(), expected)

        self.assertEqual(Channel.objects.count(), initial_count)
        self.channel_a.refresh_from_db()
        self.assertEqual(self.channel_a.name, "Channel A")
        self.assertTrue(self.channel_a.is_active)

    @patch("weni.internal.channel.views.publish_channel_event")
    def test_t09_update_and_partial_update_without_user_succeed_and_preserve_modified_by(self, _mock_publish):
        admin_a = self._create_user_with_role("admin_nouser@weni.ai", self.project_a, OrgRole.ADMINISTRATOR)
        client = self._client_for(admin_a)

        put_res = client.put(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps({"name": "No User Put", "address": "addr-put", "config": {"k": "1"}}),
            content_type="application/json",
        )
        self.assertEqual(put_res.status_code, status.HTTP_200_OK)
        self.channel_a.refresh_from_db()
        self.assertEqual(self.channel_a.name, "No User Put")
        self.assertEqual(self.channel_a.modified_by, self.owner)

        patch_res = client.patch(
            self._detail_url(self.channel_a.uuid),
            data=json.dumps({"name": "No User Patch"}),
            content_type="application/json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.channel_a.refresh_from_db()
        self.assertEqual(self.channel_a.name, "No User Patch")
        self.assertEqual(self.channel_a.modified_by, self.owner)

    def test_t10_create_and_create_wac_without_user_return_400(self):
        admin_a = self._create_user_with_role("admin_req_user@weni.ai", self.project_a, OrgRole.ADMINISTRATOR)
        client = self._client_for(admin_a)
        initial_count = Channel.objects.count()

        create_res = client.post(
            self._list_url(),
            data=json.dumps(self._create_payload(self.project_a, None)),
            content_type="application/json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_400_BAD_REQUEST)

        wac_res = client.post(
            self._create_wac_url(),
            data=json.dumps(self._create_wac_payload(self.project_a, None, "333444555")),
            content_type="application/json",
        )
        self.assertEqual(wac_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Channel.objects.count(), initial_count)

    def test_t11_viewer_role_matrix(self):
        viewer = self._create_user_with_role("viewer_matrix@weni.ai", self.project_a, OrgRole.VIEWER)
        client = self._client_for(viewer)
        initial_count = Channel.objects.count()

        self.assertEqual(client.get(self._list_url()).status_code, status.HTTP_200_OK)
        self.assertEqual(
            client.get(self._list_url(org=str(self.project_a.project_uuid))).status_code, status.HTTP_200_OK
        )
        self.assertEqual(client.get(self._detail_url(self.channel_a.uuid)).status_code, status.HTTP_200_OK)

        self.assertEqual(
            client.post(
                self._list_url(),
                data=json.dumps(self._create_payload(self.project_a, viewer.email)),
                content_type="application/json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            client.post(
                self._create_wac_url(),
                data=json.dumps(self._create_wac_payload(self.project_a, viewer.email, "555666777")),
                content_type="application/json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            client.put(
                self._detail_url(self.channel_a.uuid),
                data=json.dumps({"name": "X", "address": "a", "config": {}, "user": viewer.email}),
                content_type="application/json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            client.patch(
                self._detail_url(self.channel_a.uuid),
                data=json.dumps({"name": "X", "user": viewer.email}),
                content_type="application/json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            client.delete(self._detail_url(self.channel_a.uuid, user=viewer.email)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(Channel.objects.count(), initial_count)
        self.channel_a.refresh_from_db()
        self.assertTrue(self.channel_a.is_active)

    def test_t12_customer_support_role_matrix(self):
        support_user = self._create_user_with_role("support@weni.ai")
        channel_read_perm = Permission.objects.get(
            content_type__app_label="channels", codename="channel_read"
        )
        support_group, _ = Group.objects.get_or_create(name="Customer Support")
        support_group.permissions.add(channel_read_perm)
        support_user.groups.add(support_group)

        client = self._client_for(support_user)
        initial_count = Channel.objects.count()

        # D-11: innate channels.channel_read allows retrieve across orgs
        self.assertEqual(client.get(self._detail_url(self.channel_a.uuid)).status_code, status.HTTP_200_OK)
        self.assertEqual(client.get(self._detail_url(self.channel_b.uuid)).status_code, status.HTTP_200_OK)

        list_res = client.get(self._list_url())
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(list_res.json(), [])

        self.assertEqual(
            client.get(self._list_url(org=str(self.project_a.project_uuid))).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            client.post(
                self._list_url(),
                data=json.dumps(self._create_payload(self.project_a, support_user.email)),
                content_type="application/json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            client.post(
                self._create_wac_url(),
                data=json.dumps(self._create_wac_payload(self.project_a, support_user.email, "666777888")),
                content_type="application/json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            client.put(
                self._detail_url(self.channel_a.uuid),
                data=json.dumps({"name": "X", "address": "a", "config": {}, "user": support_user.email}),
                content_type="application/json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            client.patch(
                self._detail_url(self.channel_a.uuid),
                data=json.dumps({"name": "X", "user": support_user.email}),
                content_type="application/json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            client.delete(self._detail_url(self.channel_a.uuid, user=support_user.email)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(Channel.objects.count(), initial_count)

    def test_t13_channels_visible_to_parity_with_has_org_perm(self):
        users = [self._create_user_with_role("norole@weni.ai")]
        for role in OrgRole:
            users.append(self._create_user_with_role(f"parity_{role.name.lower()}@weni.ai", self.project_a, role))

        superuser = User.objects.create_user(
            username="super_parity@weni.ai", password="123", email="super_parity@weni.ai", is_superuser=True
        )
        users.append(superuser)

        innate_user = self._create_user_with_role("innate_read@weni.ai")
        channel_read_perm = Permission.objects.get(
            content_type__app_label="channels", codename="channel_read"
        )
        innate_user.user_permissions.add(channel_read_perm)
        users.append(innate_user)

        all_channels = list(Channel.objects.select_related("org").all())
        for perm in ("channels.channel_list", "channels.channel_read"):
            for user in users:
                visible_ids = set(channels_visible_to(user, perm).values_list("id", flat=True))
                expected_ids = {ch.id for ch in all_channels if user.has_org_perm(ch.org, perm)}
                self.assertEqual(visible_ids, expected_ids, f"Parity mismatch for {user.email} on {perm}")

    def test_t14_anonymous_requests_return_401_on_all_actions(self):
        client = self._client_for(None)
        initial_count = Channel.objects.count()

        self.assertEqual(
            client.post(
                self._list_url(),
                data=json.dumps(self._create_payload(self.project_a, self.owner.email)),
                content_type="application/json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            client.post(
                self._create_wac_url(),
                data=json.dumps(self._create_wac_payload(self.project_a, self.owner.email, "888999000")),
                content_type="application/json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(client.get(self._list_url()).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(client.get(self._detail_url(self.channel_a.uuid)).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            client.put(
                self._detail_url(self.channel_a.uuid),
                data=json.dumps({"name": "X", "address": "a", "config": {}}),
                content_type="application/json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            client.patch(
                self._detail_url(self.channel_a.uuid),
                data=json.dumps({"name": "X"}),
                content_type="application/json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            client.delete(self._detail_url(self.channel_a.uuid, user=self.owner.email)).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(Channel.objects.count(), initial_count)
        self.channel_a.refresh_from_db()
        self.assertTrue(self.channel_a.is_active)

    @patch("weni.internal.channel.views.publish_channel_event")
    def test_t15_editor_creating_channel_is_not_elevated_to_administrator(self, _mock_publish):
        editor = self._create_user_with_role("editor_a@weni.ai", self.project_a, OrgRole.EDITOR)
        client = self._client_for(editor)

        res = client.post(
            self._list_url(),
            data=json.dumps(self._create_payload(self.project_a, editor.email)),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(self.project_a.org.administrators.filter(id=editor.id).exists())

    def test_t16_malformed_org_uuid_and_non_object_body_return_403_not_500(self):
        admin_a = self._create_user_with_role("admin_malformed@weni.ai", self.project_a, OrgRole.ADMINISTRATOR)
        client = self._client_for(admin_a)
        initial_count = Channel.objects.count()

        bad_create = client.post(
            self._list_url(),
            data=json.dumps(
                {"org": "not-a-uuid", "user": admin_a.email, "data": {"name": "X"}, "channeltype_code": "WWC"}
            ),
            content_type="application/json",
        )
        self.assertEqual(bad_create.status_code, status.HTTP_403_FORBIDDEN)

        bad_wac = client.post(
            self._create_wac_url(),
            data=json.dumps({"org": "not-a-uuid", "user": admin_a.email, "phone_number_id": "1", "config": {}}),
            content_type="application/json",
        )
        self.assertEqual(bad_wac.status_code, status.HTTP_403_FORBIDDEN)

        bad_list = client.get(self._list_url(org="not-a-uuid"))
        self.assertEqual(bad_list.status_code, status.HTTP_403_FORBIDDEN)

        list_body = client.post(
            self._list_url(),
            data=json.dumps(["not", "an", "object"]),
            content_type="application/json",
        )
        self.assertEqual(list_body.status_code, status.HTTP_403_FORBIDDEN)

        self.assertEqual(Channel.objects.count(), initial_count)

    def test_t17_channel_endpoint_declares_no_is_authenticated_or_allow_any(self):
        self.assertEqual(ChannelEndpoint.permission_classes, [ChannelPermission])
        for perm_cls in ChannelEndpoint.permission_classes:
            mro = perm_cls.__mro__
            self.assertNotIn(IsAuthenticated, mro)
            self.assertNotIn(AllowAny, mro)


class ListChannelAvailableTestCase(TembaTest, TembaRequestMixin):
    url = "/api/v2/flows-backend/channels/"

    def setUp(self):
        super().setUp()
        content_type = ContentType.objects.get_for_model(User)
        self.user = User.objects.create_user(username="fake@weni.ai", password="123", email="fake@weni.ai")
        self.admin.user_permissions.create(codename="can_communicate_internally", content_type=content_type)

    def test_list_all_channels(self):
        factory = APIRequestFactory()
        view = AvailableChannels.as_view({"get": "list"})
        view.permission_classes = []

        request = factory.get(self.url)
        force_authenticate(request, user=self.admin)
        response = view(request)
        total_attrs = 0

        channel_types = response.data.get("channel_types")
        for key in channel_types.keys():
            attributes = response.data.get("channel_types").get(key)
            if attributes:
                if len(attributes) > 0:
                    total_attrs += 1

        # checks if status code is 200 - ok
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # checks if the amount of #types returned is equivalent to the available response types
        self.assertEqual(len(TYPES), len(response.data.get("channel_types")))
        # checks if response data have existing attributes
        self.assertEqual(total_attrs, len(TYPES))

    def test_list_channels_without_authentication(self):
        """testing without authenticated user"""
        factory = APIRequestFactory()
        view = AvailableChannels.as_view({"get": "list"})

        request = factory.get(self.url)
        response = view(request)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_channels_without_permission(self):
        """testing user without permission"""
        factory = APIRequestFactory()
        view = AvailableChannels.as_view({"get": "list"})

        request = factory.get(self.url)
        force_authenticate(request, user=self.user)
        response = view(request)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_retrieve_channel_with_permission(self):
        """Testing retrieve response is ok"""
        have_attribute = False
        have_form = False
        form_ok = True

        factory = APIRequestFactory()
        request = factory.get(self.url)
        view = AvailableChannels.as_view({"get": "retrieve"})
        view.permission_classes = []
        force_authenticate(request, user=self.admin)
        response = view(request, "ac")

        if response.data.get("attributes"):
            have_attribute = True

        if response.data.get("form"):
            have_form = True
            if len(response.data.get("form")) > 0:
                form = response.data.get("form")
                for field in form:
                    if not field.get("name") or not field.get("type") or not field.get("help_text"):
                        form_ok = False

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(True, have_attribute)
        if have_form:
            self.assertEqual(True, form_ok)

    def test_retrieve_channel_without_permission(self):
        """testing retrieve without permission"""
        factory = APIRequestFactory()
        view = AvailableChannels.as_view({"get": "retrieve"})

        request = factory.get(self.url)
        force_authenticate(request, user=self.user)
        response = view(request, "ac")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_retrieve_channel_without_authentication(self):
        """testing retrieve without being authenticated"""
        factory = APIRequestFactory()
        view = AvailableChannels.as_view({"get": "retrieve"})

        request = factory.get(self.url)
        response = view(request, "ac")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def get_url_namespace(self):
        return "api.v2.flows_backend.channels-list"

    '''def test_invalid_response_info_form(self):
        """test missing values"""
        self.assertEqual(extract_form_info("", "name_field"), None)

    def test_invalid_response_info_type(self):
        """test missing values"""
        self.assertEqual(extract_type_info(""), None)'''


'''class FormatFunctionTestCase(TestCase):
    types = TYPES

    def test_form_with_values(self):
        """ checks if the treatment was done correctly """
        test_form = {
            'widget': to_object(**{'input_type': 'text'}),
            'help_text': 'test field',
            'label': 'test_label'
        }

        expect_form = {
            'name': 'test_form01',
            'type': 'text',
            'help_text': 'test field'
        }

        result = extract_form_info(to_object(**test_form),'test_form01')
        self.assertEqual(result, expect_form)

    def test_form_without_name_value(self):
        """ check response without #name attribute """
        test_form = {
            'widget': to_object(**{'input_type': 'text'}),
            'help_text': 'test field',
            'label': 'test_label'
        }
        result = extract_form_info(to_object(**test_form),'')
        self.assertEqual(result, None)

    def test_form_without_type_value(self):
        """ check response without #widget attribute """
        test_form = {
            'help_text': 'test field',
            'label': 'test_label'
        }
        result = extract_form_info(to_object(**test_form),'test_form03')
        self.assertEqual(result, None)

    def test_type_contains_code_and_name(self):
        """ make sure that all results have code and name """
        have_code_name = True
        for value in self.types:
            type_in = self.types[value]
            result = extract_type_info(type_in)
            if not (result.get('code')) or not (result.get('name')):
                have_code_name = False

        self.assertEqual(have_code_name, True)

    def test_all_types_response_contains_dict(self):
        """ make sure that all results have been processed and converted to dictionaries """
        for value in self.types:
            type_in = self.types[value]
            result = extract_type_info(type_in)
            self.assertEqual(type(result), dict)


class to_object:
    def __init__(self, **entries):
        return self.__dict__.update(entries)
'''
