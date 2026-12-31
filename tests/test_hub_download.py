"""Offline HTTP fixtures for the model catalog's optional private Hub login."""
from io import BytesIO
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_store as store

DUMMY = "hf_LOCAL_TEST_ONLY"
SOURCE = store.MODELS["reranker_q4"].url
CDN = "https://delivery.invalid/model"


class HubAuthTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"HF_TOKEN": DUMMY}, clear=True))
        self.opener = self.enterContext(patch.object(store.request, "build_opener")).return_value

    def test_public_files_do_not_require_credentials(self):
        with patch.object(store, "_hf_read_token", side_effect=AssertionError("unneeded")):
            for model in store.MODELS.values():
                store._open(model.url, 0)
                req, = self.opener.open.call_args.args
                self.assertEqual(req.full_url, model.url)
                self.assertIsNone(req.get_header("Authorization"))

    def test_private_login_does_not_follow_redirect(self):
        for model in store.MODELS.values():
            self.opener.open.reset_mock()
            self.opener.open.side_effect = [HTTPError(model.url, 401, "", {}, BytesIO()), BytesIO()]
            store._open(model.url, 90)
            first, retry = (call.args[0] for call in self.opener.open.call_args_list)
            self.assertIsNone(first.get_header("Authorization"))
            self.assertEqual(retry.get_header("Authorization"), "Bearer " + DUMMY)
            self.assertEqual(retry.get_header("Range"), "bytes=90-")
            redirected = store._HTTPSOnly().redirect_request(retry, None, 302, "", {}, CDN)
            self.assertEqual(redirected.get_header("Range"), "bytes=90-")
            self.assertIsNone(redirected.get_header("Authorization"))

    def test_no_login_for_custom_url_or_redirect_error(self):
        for url, failing_url in ((CDN, CDN), (SOURCE, CDN), (SOURCE+"?via=custom", SOURCE+"?via=custom")):
            self.opener.open.side_effect = HTTPError(failing_url, 403, "", {}, BytesIO())
            with patch.object(store, "_hf_read_token", side_effect=AssertionError("unexpected")):
                with self.assertRaises(HTTPError):
                    store._open(url, 0)

    def test_long_session_credentials(self):
        sample = DUMMY + ".session." + "z" * 840
        os.environ["HF_TOKEN"] = sample
        self.assertEqual(store._hf_read_token(), sample)
        for bad in (sample + " extra", sample + "\r\nSecond: value", sample * 6):
            os.environ["HF_TOKEN"] = bad
            self.assertEqual(store._hf_read_token(), "")

    def test_disable_and_malformed_credentials(self):
        os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "yes"
        self.assertEqual(store._hf_read_token(), "")
        os.environ.clear()
        with tempfile.TemporaryDirectory() as d:
            os.environ["HF_HOME"] = d
            path = Path(d)/"token"
            path.write_text(DUMMY + "\n", encoding="ascii")
            self.assertEqual(store._hf_read_token(), DUMMY)
            path.write_text(DUMMY + "\nInvalid: x", encoding="ascii")
            self.assertEqual(store._hf_read_token(), "")
