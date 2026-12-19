"""本机 H4.7 试验使用虚构框，不读取用户文件，不依赖网络或外部模型。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from generation import local_portrait as trial
from generation.web_budget import reserve_submission, WebBudgetBlocked


class LocalPortraitTests(unittest.TestCase):
    def test_multi_face_rejected_even_when_one_is_larger(self):
        face = [110, 120, 200, 250, .94]
        for faces in (None, [], [face, [20, 20, 40, 44, .71]],
                      [[0, 0, 20, 20, .99]], [[110, 120, 200, 250, .79]]):
            with self.subTest(faces=faces), self.assertRaises(ValueError):
                trial.single_face(faces, .5, 1000, 1200)
        self.assertEqual(trial.single_face([face], .5, 1000, 1200), (220, 240, 400, 500))

    def test_requires_localhost_pinned_detector_and_budget(self):
        host, route = '127.0.0.1', trial.PROVIDER
        env = dict(HIMA_WEB_BUDGET_ID='test', HIMA_WEB_BUDGET_FEN='46', HIMA_WEB_UNIT_FEN='23')
        with tempfile.TemporaryDirectory() as tmp:
            detector = Path(tmp) / 'fixture'
            detector.write_bytes(b'fixture')
            with self.assertRaises(ValueError):
                trial.trial_id(host, route, env, detector)
            with patch.object(trial, "DETECTOR_SHA", trial.sha256(b'fixture').hexdigest()):
                self.assertEqual(trial.trial_id(host, route, env, detector), 'test')
                for a, b, c in [('0.0.0.0', route, env), (host, 'comfyui', env), (host, route, {}),
                                (host, route, dict(env, HIMA_WEB_UNIT_FEN='18')),
                                (host, route, dict(env, HIMA_PERSON_CHANNEL='consumer'))]:
                    with self.assertRaises(ValueError):
                        trial.trial_id(a, b, c, detector)

    def test_t03_cannot_be_submitted_unmetered(self):
        choice = dict(provider=trial.PROVIDER, reference_mode='T03', prompt_version=trial.RECIPE)
        with self.assertRaises(WebBudgetBlocked):
            reserve_submission(None, {}, 'id', choice, None)
        with self.assertRaises(ValueError):
            trial.request(b'fixture', dict(choice, person_model='changed-model'))
