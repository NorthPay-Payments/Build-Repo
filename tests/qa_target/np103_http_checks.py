"""NP-103 local observable audit contract and Tester's 422 threshold criterion."""

import io
import json
import logging
from datetime import datetime

from ticket_http_support import TicketHTTPCase


class NP103HTTP(TicketHTTPCase):
    def setUp(self):
        super().setUp()
        self.stream = io.StringIO()
        self.logger = logging.getLogger("northpay.audit")
        self.old_level = self.logger.level
        self.handler = logging.StreamHandler(self.stream)
        self.logger.addHandler(self.handler)
        self.logger.setLevel(logging.INFO)

    def tearDown(self):
        self.logger.removeHandler(self.handler)
        self.logger.setLevel(self.old_level)
        super().tearDown()

    def refund(self, payment, amount, **extra):
        return self.request(
            "POST",
            f"/payments/{payment}/refunds",
            {"amount": amount, "actor": "qa-requester", **extra},
        )

    def entries(self):
        lines = self.stream.getvalue().splitlines()
        try:
            return [json.loads(line) for line in lines if line.strip()]
        except json.JSONDecodeError:
            self.fail("Audit logger did not emit JSON objects")

    def test_successful_refund_audit_has_required_fields(self):
        payment = self.payment()
        self.assertEqual(self.refund(payment, 25)[0], 201)
        entries = self.entries()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["payment_id"], payment)
        self.assertEqual(entry["amount"], 25)
        self.assertEqual(entry["actor"], "qa-requester")
        timestamp = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
        self.assertIsNotNone(timestamp.tzinfo)

    def test_exactly_500_does_not_require_second_approver(self):
        payment = self.payment()
        self.assertEqual(self.refund(payment, 500)[0], 201)
        self.assertEqual(len(self.entries()), 1)

    def test_above_500_without_approval_rejects_without_consuming_balance(self):
        payment = self.payment()
        self.assertEqual(self.refund(payment, 500.01)[0], 422)
        self.assertEqual(self.entries(), [])
        self.assertEqual(self.refund(payment, 500)[0], 201)
        self.assertEqual(self.refund(payment, 500)[0], 201)

    def test_true_second_approver_allows_above_500(self):
        payment = self.payment()
        self.assertEqual(self.refund(payment, 600, second_approver=True)[0], 201)
        self.assertEqual(len(self.entries()), 1)

    def test_non_true_flags_do_not_authorize_large_refund(self):
        for flag in (False, "true", 1, None):
            with self.subTest(flag=repr(flag)):
                payment = self.payment()
                self.assertEqual(self.refund(payment, 600, second_approver=flag)[0], 422)

    def test_successful_refunds_append_audit_entries(self):
        payment = self.payment()
        self.assertEqual(self.refund(payment, 10)[0], 201)
        first = self.stream.getvalue()
        self.assertEqual(self.refund(payment, 20)[0], 201)
        self.assertTrue(self.stream.getvalue().startswith(first))
        self.assertEqual([e["amount"] for e in self.entries()], [10, 20])

    def test_audit_does_not_include_full_card_data(self):
        payment = self.payment()
        synthetic_pan = "".join(["4111", "1111", "1111", "1111"])
        self.assertEqual(self.refund(payment, 25, card_number=synthetic_pan)[0], 201)
        if synthetic_pan in self.stream.getvalue():
            self.fail("Audit emitted a synthetic full card number")
