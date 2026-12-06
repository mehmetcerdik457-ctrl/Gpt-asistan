import asyncio
import unittest
from worker_fleet.registry import WORKERS, dispatch, fleet_status

class WorkerFleetTests(unittest.TestCase):
    def test_all_50_slots_report_missing_adapters_honestly(self):
        ids = [worker.id for worker in WORKERS]
        self.assertEqual(len(set(ids)), 50)
        self.assertEqual(fleet_status()["live_model_workers"], 0)
        result = asyncio.run(dispatch(ids, 4))
        self.assertEqual([row["worker"]["id"] for row in result], ids)
        self.assertTrue(all(row["result"]["status"] == "NOT_CONFIGURED" for row in result))

    def test_invalid_concurrency(self):
        with self.assertRaises(ValueError):
            asyncio.run(dispatch(["worker-01"], 9))
