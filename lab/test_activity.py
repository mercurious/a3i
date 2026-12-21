"""python3 lab/test_activity.py — b13019 single-slot transitions, no model or session bus."""
import unittest

import activity


class PrivateWorker(unittest.TestCase):
    def test_router_turn(self):
        phase = None
        for event, expected in [
            (b"srv    load_model: loading model 'weights'", 'Loading'),
            (b'srv  server_run_i: model loaded', None),
            (b'slot launch_slot_: id  0 | task 0 | processing task, is_child = 0', 'Reading'),
            (b'slot print_timing: id  0 | task 0 | prompt processing, n_tokens = 395', 'Reading'),
            (b'slot init_sampler: id  0 | task 0 | init sampler, took 0.05 ms', 'Writing'),
            (b'slot print_timing: id  0 | task 0 | n_gen = 100', 'Writing'),
            (b'slot      release: id  0 | task 0 | stop processing: n_tokens = 1379', None),
        ]:
            phase = activity.transition(phase, b'[60889] 0.12.345.678 I ' + event)
            self.assertEqual(phase, expected, event)

    def test_no_trace_and_early_exit(self):
        self.assertEqual(activity.transition('Reading', b'I slot print_timing: id  0 | task 1 | n_gen = 100'), 'Writing')
        self.assertIsNone(activity.transition('Loading', b'E srv    load_model: failed to load model, error'))
        self.assertIsNone(activity.transition('Writing', b'I srv           run: instance name=test exited with status 1'))
        self.assertIsNone(activity.transition(None, b'I slot launch_slot_: id  0 | task -1 | sampler params:'))


if __name__ == '__main__':
    unittest.main()
