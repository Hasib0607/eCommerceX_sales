import unittest
from unittest.mock import patch

from bot import whatsapp_sender


class FakeResponse:
    ok = True
    status_code = 200
    text = ""

    def json(self):
        return {"success": True, "messageId": "gateway-message-1"}


class DynamicWhatsAppGatewayTests(unittest.TestCase):
    def setUp(self):
        self.requests = []

    def fake_post(self, url, **kwargs):
        self.requests.append((url, kwargs))
        return FakeResponse()

    def sender_patches(self, lead=None):
        return (
            patch.object(whatsapp_sender, "WHATSAPP_GATEWAY_BASE_URL", "https://gateway.example"),
            patch.object(whatsapp_sender, "WHATSAPP_GATEWAY_TYPING_ENABLED", True),
            patch.object(whatsapp_sender, "WHATSAPP_GATEWAY_READ_ENABLED", True),
            patch.object(whatsapp_sender, "get_lead_by_session", return_value=lead),
            patch.object(whatsapp_sender.requests, "post", side_effect=self.fake_post),
        )

    def test_text_send_uses_saved_reply_jid_with_dynamic_tenant(self):
        patches = self.sender_patches({
            "whatsapp_reply_to_jid": "8801700000000@lid",
            "whatsapp_gateway_tenant_id": "79",
        })
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            result = whatsapp_sender.send_via_whatsapp_gateway_text({
                "session_id": "8801700000000",
                "message_text": "Hello",
            })

        payload = self.requests[0][1]["json"]
        self.assertTrue(result["success"])
        self.assertEqual(payload["replyToJid"], "8801700000000@lid")
        self.assertEqual(payload["tenantId"], "79")
        self.assertEqual(payload["tenant_id"], "79")
        self.assertEqual(payload["gateway_tenant_id"], "79")

    def test_media_typing_and_read_use_dynamic_tenant(self):
        patches = self.sender_patches({
            "whatsapp_remote_jid": "8801800000000@s.whatsapp.net",
            "whatsapp_gateway_tenant_id": "79",
        })
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            whatsapp_sender.send_via_whatsapp_gateway_media({
                "session_id": "8801800000000",
                "message_type": "image",
                "message_text": "Image",
                "image_url": "https://example.com/image.jpg",
            })
            whatsapp_sender.send_whatsapp_gateway_typing("8801800000000", True)
            whatsapp_sender.maybe_mark_whatsapp_inbound_read(
                "8801800000000",
                "incoming-message-1",
                remote_jid="8801800000000@s.whatsapp.net",
            )

        self.assertEqual(len(self.requests), 3)
        for _, request_data in self.requests:
            self.assertEqual(request_data["json"]["tenantId"], "79")
            self.assertEqual(request_data["json"]["tenant_id"], "79")
            self.assertEqual(request_data["json"]["gateway_tenant_id"], "79")
            self.assertEqual(
                request_data["json"]["replyToJid"],
                "8801800000000@s.whatsapp.net",
            )

    def test_text_send_blocks_when_no_tenant_is_saved(self):
        patches = self.sender_patches(None)
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            with self.assertRaisesRegex(ValueError, "gateway_tenant_id is required"):
                whatsapp_sender.send_via_whatsapp_gateway_text({
                    "session_id": "01700000000",
                    "message_text": "Hello",
                })

        self.assertEqual(self.requests, [])

    def test_outbound_explicit_tenant_can_send_without_lead(self):
        patches = self.sender_patches(None)
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            result = whatsapp_sender.send_via_whatsapp_gateway_text({
                "session_id": "01700000000",
                "message_text": "Hello",
                "gateway_tenant_id": "79",
            })

        payload = self.requests[0][1]["json"]
        self.assertTrue(result["success"])
        self.assertEqual(payload["phoneNumber"], "8801700000000")
        self.assertNotIn("replyToJid", payload)
        self.assertEqual(payload["tenantId"], "79")
        self.assertEqual(payload["tenant_id"], "79")
        self.assertEqual(payload["gateway_tenant_id"], "79")

    def test_text_send_blocks_non_ebitans_tenant(self):
        patches = self.sender_patches({
            "whatsapp_reply_to_jid": "8801700000000@lid",
            "whatsapp_gateway_tenant_id": "72",
        })
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            with self.assertRaisesRegex(ValueError, "not allowed"):
                whatsapp_sender.send_via_whatsapp_gateway_text({
                    "session_id": "8801700000000",
                    "message_text": "Hello",
                })

        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()
