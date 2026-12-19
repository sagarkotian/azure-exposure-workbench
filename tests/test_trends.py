"""Synthetic trend coverage and tenant isolation."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from exposure_engine import analyze, trends
from exposure_engine.__main__ import export
from exposure_engine.demo import TENANT, demo
from exposure_engine.reviews import ReviewStore
from exposure_engine.workbench import load_model


class History(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        demo(self.root/'current')
        self.current = analyze(self.root/'current')
        self.tenant = self.current['tenants'][TENANT]

    def test_counts_and_partial_evidence(self):
        point, = trends.points(self.current)
        self.assertEqual((point['configured'], point['observed'], point['complete']), (2, 0, False))
        for query in trends.ENTRY_INPUTS:
            self.tenant['coverage'][query]['status'] = 'complete'
        self.assertTrue(trends.points(self.current)[0]['complete'])
        self.tenant['visible'] = []
        self.assertFalse(trends.points(self.current)[0]['complete'])
        demo(self.root/'failed', missing=True)
        failure, = trends.points(analyze(self.root/'failed'))
        self.assertFalse(failure['complete'])
        self.assertEqual(failure['configured'], 0)

    def test_missing_time_or_directory(self):
        self.tenant['identified'] = False
        self.assertFalse(trends.points(self.current))
        self.tenant.update(identified=True, collected=None)
        self.assertFalse(trends.points(self.current))

    def test_export_and_open(self):
        demo(self.root/'old', earlier=True)
        export(self.root/'report', self.current, analyze(self.root/'old'), synthetic=True)
        self.assertEqual(load_model(self.root/'report')['trends'], load_model()['trends'])

    def test_separate_history_and_replay(self):
        data = load_model()
        older, current = data['trends']
        def reopen(d):
            return trends.timeline(d, ReviewStore(self.root/'reviews.sqlite3', d))
        self.assertEqual(reopen(data), [older, current])
        latest = dict(data, trends=[current])
        self.assertEqual(reopen(latest), [older, current])
        self.assertEqual(reopen(dict(latest, cloud='another')), [current])
        self.assertEqual(reopen(dict(latest, synthetic=False)), [current])
        other = dict(current, tenant='other')
        self.assertEqual(reopen(dict(latest, trends=[other])), [other])
        past = dict(data, snapshot=older['snapshot'], trends=[older])
        self.assertEqual(reopen(past), [older])

    def test_twelve_distinct_dates(self):
        current = trends.points(self.current)
        date = datetime(2025, 1, 1, tzinfo=timezone.utc)
        history = [dict(current[0], at=(date + timedelta(days=i)).isoformat(), snapshot=str(i)) for i in range(18)]
        series = trends.merge(current, history + history + [None, dict(history[0], configured=-1)])
        self.assertEqual(len(series), 12)
        self.assertEqual(series[0]['snapshot'], '7')
        self.assertEqual(series[-1], current[0])
