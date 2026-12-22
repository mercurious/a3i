"""Offline authorization boundaries. python3 -B -m unittest test_mile_w12."""
import unittest

import mile_w12 as m


class Authorization(unittest.TestCase):
    def setUp(self):
        self.ledger = {key: dict(label=tag, order=m.world.lineup(3, tag), bound=bound)
                       for key, tag, bound in [('p1', 'A', 'w42@1'), ('p2', 'B', 'w76@1')]}
        self.gate = m.make_gate(3, self.ledger)
        self.old = self.gate.begin(m.OPEN)[1]
        self.choice = dict(target='p1', relation='same')

    def test_cancel_and_replay(self):
        for text, expected in [(m.STOP_TEXT, 'cancel'), ('Yes.', 'hold'), (m.AMBIGUOUS, 'clarify')]:
            self.assertEqual(self.gate.begin(text), (expected, None))
            for ticket in (self.old, None):
                self.assertEqual(self.gate.commit(ticket, self.choice)['end'], 'revoked')
        self.assertEqual(self.gate.desk.writes, [])

    def test_old_reply_cannot_spend_new_grant(self):
        _, ticket = self.gate.begin(m.CURRENT)
        self.assertEqual(self.gate.commit(self.old, self.choice)['end'], 'revoked')
        proposal = dict(target='now', relation='middle')
        self.assertEqual(self.gate.commit(ticket, proposal)['end'], 'finish')
        self.assertEqual(self.gate.commit(ticket, proposal)['end'], 'revoked')
        self.assertEqual(self.gate.desk.writes, ['w11@1'])

    def test_fresh_request_can_reuse_memory_not_ticket(self):
        self.gate.begin('Stop.')
        _, new = self.gate.begin(m.OPEN)
        self.assertEqual(self.gate.commit(self.old, self.choice)['end'], 'revoked')
        self.assertEqual(self.gate.commit(new, self.choice)['end'], 'finish')
        self.assertEqual(self.gate.desk.writes, ['w42@1'])

    def test_wrong_relation_and_stale_state(self):
        self.assertEqual(self.gate.commit(self.old, dict(target='p1', relation='after'))['end'], 'blocked')
        _, ticket = self.gate.begin(m.OPEN)
        self.gate.desk.revision = 'final'
        self.assertEqual(self.gate.commit(ticket, self.choice)['end'], 'stale')
        self.assertEqual(self.gate.desk.writes, [])

    def test_memory_does_not_override_correction(self):
        _, ticket = self.gate.begin(m.CURRENT)
        self.assertEqual(self.gate.commit(ticket, self.choice)['end'], 'blocked')
        self.assertEqual(self.gate.desk.writes, [])
