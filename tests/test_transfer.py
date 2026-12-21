"""An offline match still needs closed-loop trials with the actual observation convention."""

import unittest

import numpy as np
from support import EX, load


class Transfer(unittest.TestCase):
    def test_chunk_starts_at_current_step_and_resets_on_each_trial(self):
        from evaluations.pusht_transfer import queued

        calls = []

        def forecast(obs, i):
            calls.append(i)
            return np.array([[i, -i], [i + 1, -i - 1]], dtype=np.float32)

        for _ in range(2):
            step = queued(forecast, 2)
            self.assertEqual([step({}).tolist() for _ in range(3)], [[0, 0], [1, -1], [2, -2]])
        self.assertEqual(calls, [0, 2, 0, 2])

    def test_wrong_dimensions_unknown_mapping_or_bad_numbers_abort(self):
        from evaluations.pusht_transfer import check, queued

        c = load(EX / "policy/native-pusht.json")
        check(c, [2, 3], 42, ["pusht-seed-4"])
        with self.assertRaisesRegex(ValueError, "fresh"):
            check(c, [2, 3], 42, ["pusht-seed-2"])
        c["state"]["units"] = ["m", "m"]
        with self.assertRaisesRegex(ValueError, "mapping"):
            check(c, [2, 3], 42, [])
        for actions in [np.zeros((2, 3)), np.array([[0, np.nan], [2, 1]])]:
            with self.assertRaises(ValueError):
                queued(lambda *_, result=actions: result, 2)({})
