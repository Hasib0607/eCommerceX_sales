import os
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask

from bot import auth, db
from bot.admin_api import register_admin_routes


class SalesV2AdminUiRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "admin-ui.db")
        self.patches = [
            patch.object(db, "DATABASE_BACKEND", "sqlite"),
            patch.object(db, "DATABASE_PATH", self.db_path),
            patch.object(db, "DATABASE_URL", ""),
            patch.object(auth, "ADMIN_API_TOKEN", "test-token"),
            patch.dict(os.environ, {"SALES_V2_OPENAI_ENABLED": "0"}),
        ]
        for item in self.patches:
            item.start()
        db.init_db()
        self.app = Flask(__name__)
        register_admin_routes(self.app, lambda _lead: "")
        self.client = self.app.test_client()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp_dir.cleanup()

    def test_prefixed_reply_engine_route_saves_v2(self):
        response = self.client.post(
            "/api/sales/reply-engine",
            json={"engine": "v2"},
            headers={"X-Admin-Token": "test-token"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["active_engine"], "v2")

        response = self.client.get(
            "/api/sales/reply-engine",
            headers={"X-Admin-Token": "test-token"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["active_engine"], "v2")

    def test_prefixed_tracking_status_route_loads(self):
        response = self.client.get(
            "/api/sales/v2/customer-tracking/status",
            headers={"X-Admin-Token": "test-token"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["success"])
        self.assertIn("tracked_customers", payload["status"])

    def test_whatsapp_gateway_tenant_route_saves_project_tenant(self):
        response = self.client.post(
            "/api/whatsapp-gateway/tenant",
            json={"tenantId": "79"},
            headers={"X-Admin-Token": "test-token"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["tenant_id"], "79")
        self.assertIn("whatsapp_gateway_otp_tenant_id_", payload["setting_key"])

        response = self.client.get(
            "/api/whatsapp-gateway/tenant",
            headers={"X-Admin-Token": "test-token"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["tenant_id"], "79")

    def test_whatsapp_gateway_tenant_route_rejects_non_ebitans_tenant(self):
        response = self.client.post(
            "/api/whatsapp-gateway/tenant",
            json={"tenantId": "72"},
            headers={"X-Admin-Token": "test-token"},
        )

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertFalse(payload["success"])
        self.assertIn("not allowed", payload["error"])


if __name__ == "__main__":
    unittest.main()
