import unittest

from tools.replay_inventory import replay


class ReplayTests(unittest.TestCase):
    def test_fault_cycle(self):
        result = replay(10, 10000)
        for key in ('wrong_payloads','unexpected_misses','missing','extra','pending','false_removals','final_misses',
                    'missed_receipts','duplicate_receipts'):
            self.assertEqual(result[key], 0, key)
        self.assertEqual(result['outbox_events'], 3)
        self.assertEqual(result['failed_attempts'], 1)
        self.assertEqual(len(result['raw_receipt_ms']), 2)

    def test_ack_loss_can_duplicate_a_receipt(self):
        result = replay(10, analysis=False, lose_ack=True)
        self.assertEqual(result['extra'], 0)
        self.assertEqual(result['duplicate_receipts'], 1)
        self.assertEqual(result['pending'], 0)
