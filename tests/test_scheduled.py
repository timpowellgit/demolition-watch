import subprocess
import unittest
from unittest.mock import patch

from demolition_watch.ingest import scheduled


class ScheduleTest(unittest.TestCase):
    def test_timeout_and_failure_do_not_block_later_sources(self):
        with patch.object(scheduled.subprocess, "run", side_effect=[
            subprocess.TimeoutExpired("ingest", 10), subprocess.CalledProcessError(1, "ingest"),
            *[None for _ in scheduled.DATASET_ORDER[2:]],
        ]) as run:
            self.assertEqual(scheduled.refresh(), list(scheduled.DATASET_ORDER[:2]))
            self.assertEqual([call.args[0][-1] for call in run.call_args_list],
                             list(scheduled.DATASET_ORDER))
