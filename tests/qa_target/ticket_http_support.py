"""Local HTTP fixture for explicit target-repository QA checks."""

import http.client
import importlib.util
import json
import threading
import unittest
import uuid
from pathlib import Path


class TicketHTTPCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("qa_ticket_target", Path.cwd() / "app.py")
        cls.app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.app)
        cls.server = cls.app.create_server(port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        self.app.PaymentHandler.payments = {}
        self.key = "qa-" + uuid.uuid4().hex

    def request(self, method, path, payload=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            connection.request(
                method,
                path,
                body=json.dumps(payload) if payload is not None else None,
                headers={"Content-Type": "application/json", **(headers or {})},
            )
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def payment(self, amount=1000):
        status, payment = self.request("POST", "/payments", {"amount": amount, "currency": "USD"})
        self.assertEqual(status, 201)
        status, _ = self.request("POST", f"/payments/{payment['id']}/capture")
        self.assertEqual(status, 200)
        return payment["id"]
