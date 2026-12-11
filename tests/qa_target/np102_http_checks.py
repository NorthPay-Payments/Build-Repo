"""NP-102 local AC. Conflict=409 follows the Tester's golden fixture, not Planner's 422."""

from concurrent.futures import ThreadPoolExecutor

from ticket_http_support import TicketHTTPCase


class NP102HTTP(TicketHTTPCase):
    def create(self, body=None, key=None):
        return self.request(
            "POST",
            "/payments",
            body or {"amount": 20, "currency": "USD"},
            {"Idempotency-Key": key} if key else {},
        )

    def test_identical_retry_returns_original_response_and_no_duplicate(self):
        first = self.create(key=self.key)
        second = self.create(key=self.key)
        self.assertEqual(first[0], 201)
        self.assertEqual(second, first)
        self.assertEqual(len(self.app.PaymentHandler.payments), 1)

    def test_different_keys_create_different_payments(self):
        first = self.create(key=self.key)
        second = self.create(key=self.key + "-other")
        self.assertEqual(first[0], 201)
        self.assertEqual(second[0], 201)
        self.assertNotEqual(first[1]["id"], second[1]["id"])
        self.assertEqual(len(self.app.PaymentHandler.payments), 2)

    def test_requests_without_keys_keep_existing_create_behavior(self):
        first, second = self.create(), self.create()
        self.assertEqual(first[0], 201)
        self.assertEqual(second[0], 201)
        self.assertNotEqual(first[1]["id"], second[1]["id"])

    def test_conflicting_body_is_rejected_and_original_replay_preserved(self):
        first = self.create(key=self.key)
        changed = self.create({"amount": 21, "currency": "USD"}, self.key)
        self.assertEqual(changed[0], 409)
        self.assertEqual(self.create(key=self.key), first)
        self.assertEqual(len(self.app.PaymentHandler.payments), 1)

    def test_semantically_identical_json_key_order_is_a_retry(self):
        first = self.create({"amount": 20, "currency": "USD"}, self.key)
        retry = self.create({"currency": "USD", "amount": 20}, self.key)
        self.assertEqual(retry, first)
        self.assertEqual(len(self.app.PaymentHandler.payments), 1)

    def test_overlapping_client_retries_create_one_payment(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(lambda _: self.create(key=self.key), range(4)))
        self.assertTrue(all(r[0] == 201 for r in replies))
        self.assertEqual(len({r[1]["id"] for r in replies}), 1)
        self.assertEqual(len(self.app.PaymentHandler.payments), 1)
