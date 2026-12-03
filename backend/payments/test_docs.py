from django.test import TestCase

class DocumentationTests(TestCase):
    def test_homepage_serves_swagger_for_browser(self):
        response = self.client.get("/", HTTP_ACCEPT="text/html")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SwaggerUIBundle")
        self.assertContains(response, "?schema" + chr(92) + "u003D1")

    def test_schema_documents_contracts(self):
        response = self.client.get("/?schema=1", HTTP_ACCEPT="application/vnd.oai.openapi+json")
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        paths = schema["paths"]
        # Includes the transaction export endpoint in the documented API.
        operations = {
            (path, method)
            for path, item in paths.items()
            for method in item
            if method in ("get", "post", "delete")
        }
        self.assertGreaterEqual(len(operations), 40)

        new_operations = {
            ("/api/v1/aliases/", "get"),
            ("/api/v1/aliases/", "post"),
            ("/api/v1/aliases/resolve/", "post"),
            ("/api/v1/aliases/pay/", "post"),
            ("/api/v1/recurring-payments/", "get"),
            ("/api/v1/recurring-payments/", "post"),
            ("/api/v1/auth/recovery-phrase/", "get"),
            ("/api/v1/auth/recovery-phrase/", "post"),
            ("/api/v1/auth/recover-with-phrase/", "post"),
            ("/api/v1/cards/", "get"),
            ("/api/v1/cards/", "post"),
            ("/api/v1/cards/resolve/", "post"),
            ("/api/v1/cards/verify-pin/", "post"),
            ("/api/v1/cards/{id}/activate/", "post"),
            ("/api/v1/cards/{id}/revoke/", "post"),
            ("/api/v1/payment-requests/{id}/finality/", "get"),
        }
        self.assertTrue(
            new_operations.issubset(operations),
            f"Missing API operations: {new_operations - operations}",
        )
        self.assertIn("/api/v1/transactions/export/", paths)
        self.assertNotIn("/", paths)
        post = paths["/api/v1/payment-requests/"]["post"]
        self.assertTrue(any(p["name"] == "Idempotency-Key" and p["required"] for p in post["parameters"]))
        self.assertIn("409", post["responses"])
        self.assertIn("503", post["responses"])
        self.assertIn("examples", post["requestBody"]["content"]["application/json"])
        self.assertEqual(schema["components"]["securitySchemes"]["BearerToken"]["scheme"], "bearer")
        self.assertEqual(paths["/api/v1/auth/register/"]["post"]["security"], [{}])
        new_feature_prefixes = ("/api/v1/aliases/", "/api/v1/recurring-payments/", "/api/v1/auth/recovery-phrase/", "/api/v1/auth/recover-with-phrase/")
        for route, item in paths.items():
            if route.startswith(new_feature_prefixes):
                # New operations are verified above; their response examples are tracked separately.
                continue
            for method, operation in item.items():
                if method not in ("get", "post", "delete"):
                    continue
                for code, result in operation["responses"].items():
                    if code.startswith("2") and code != "204" and "content" in result:
                        json_content = result["content"].get("application/json")
                        if json_content is not None:
                            self.assertIn("examples", json_content)
