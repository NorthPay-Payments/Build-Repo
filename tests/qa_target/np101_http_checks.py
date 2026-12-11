"""Independent NP-101 HTTP checks. Run only with cwd set to a Target-Repo clone.

Kept outside the editable API clone; filenames avoid default Build pytest
collection. Status choices are explicitly defined by the local QA task.
"""

import http.client
import importlib.util
import json
import threading
import unittest
from pathlib import Path


class NP101HttpAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path.cwd() / "app.py"
        spec = importlib.util.spec_from_file_location("qa_np101_target_app", source)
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

    def request(self, method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            data = json.dumps(body) if body is not None else None
            connection.request(
                method, path, body=data, headers={"Content-Type": "application/json"}
            )
            response = connection.getresponse()
            payload = json.loads(response.read())
            return response.status, payload
        finally:
            connection.close()

    def payment(self, amount=100, capture=True):
        status, data = self.request("POST", "/payments", {"amount": amount, "currency": "USD"})
        self.assertEqual(status, 201)
        payment_id = data["id"]
        if capture:
            status, _ = self.request("POST", f"/payments/{payment_id}/capture")
            self.assertEqual(status, 200)
        return payment_id

    def refund(self, payment_id, amount):
        return self.request("POST", f"/payments/{payment_id}/refunds", {"amount": amount})

    def test_partial_refund_is_created(self):
        payment_id = self.payment()
        status, _ = self.refund(payment_id, 25)
        self.assertEqual(status, 201)

    def test_exact_captured_amount_is_allowed(self):
        payment_id = self.payment()
        self.assertEqual(self.refund(payment_id, 100)[0], 201)

    def test_over_captured_amount_is_rejected(self):
        payment_id = self.payment()
        self.assertEqual(self.refund(payment_id, 101)[0], 422)

    def test_previous_refunds_reduce_remaining_balance(self):
        payment_id = self.payment()
        self.assertEqual(self.refund(payment_id, 60)[0], 201)
        # 50 is below the original 100, but exceeds the remaining 40.
        self.assertEqual(self.refund(payment_id, 50)[0], 422)
        # Rejection must not consume balance; exactly 40 remains refundable.
        self.assertEqual(self.refund(payment_id, 40)[0], 201)
        self.assertEqual(self.refund(payment_id, 1)[0], 422)

    def test_fractional_money_boundary(self):
        payment_id = self.payment(amount=0.30)
        self.assertEqual(self.refund(payment_id, 0.10)[0], 201)
        self.assertEqual(self.refund(payment_id, 0.20)[0], 201)
        self.assertEqual(self.refund(payment_id, 0.01)[0], 422)

    def test_refund_of_uncaptured_payment_is_rejected(self):
        payment_id = self.payment(capture=False)
        self.assertEqual(self.refund(payment_id, 1)[0], 409)

    def test_unknown_payment_returns_not_found(self):
        self.assertEqual(self.refund("qa-missing-payment", 1)[0], 404)

    def test_invalid_amounts_are_rejected_without_consuming_balance(self):
        for amount in (0, -1, True, "1", None, float("nan"), float("inf")):
            with self.subTest(amount=repr(amount)):
                payment_id = self.payment()
                self.assertEqual(self.refund(payment_id, amount)[0], 400)
                self.assertEqual(self.refund(payment_id, 100)[0], 201)


if __name__ == "__main__":
    unittest.main(verbosity=2)
