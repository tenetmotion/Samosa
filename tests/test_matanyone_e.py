import hashlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("samosa_matanyone_e_test", ROOT / "backend" / "service.py")
service = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = service
SPEC.loader.exec_module(service)
bridge = service.matanyone_e


class MatAnyoneETest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.destination = self.root / "matting"
        self.destination.mkdir()
        (self.destination / "previous").write_text("untouched")
        self.engine = object.__new__(service.Engine)
        self.engine.points = [{"object_id": 2}]
        self.engine.settings_mgr = SimpleNamespace(
            get_session_setting=lambda key, default: 2 if key == "selected_object_id" else default,
            save_points=mock.Mock(),
        )
        self.mask = np.full((8, 12), 255, dtype=np.uint8)
        self.engine.core = SimpleNamespace(
            load_masks_for_frame=mock.Mock(return_value=self.mask),
            VideoInfo=SimpleNamespace(total_frames=2, height=8, width=12),
            frames_dir=self.root / "frames", matting_dir=self.destination,
        )
        self.engine.cv2, self.engine.np = cv2, np
        self.engine.corridorkey_cutout_frames = ["old.exr"]
        self.runtime = mock.Mock()
        self.engine._matanyone_e_runtime = lambda: self.runtime

    def emit(self, frames, mask, output, count, job):
        self.assertEqual(frames, self.engine.core.frames_dir)
        self.assertTrue(np.array_equal(cv2.imread(str(mask), cv2.IMREAD_GRAYSCALE), self.mask))
        output.mkdir()
        for index in range(count):
            self.assertTrue(cv2.imwrite(str(output / ("%05d.png" % index)), self.mask - index * 20))

    def test_import_keeps_exact_index_and_selected_object(self):
        self.runtime.matte.side_effect = self.emit
        result = self.engine._run_matanyone_e(service.Job("matting"))
        self.engine.core.load_masks_for_frame.assert_called_once_with(
            0, self.engine.points, return_combined=True, object_id_filter=2,
        )
        self.assertEqual(result, {"model": "MatAnyone-E", "frames": 2, "object_id": 2, "combined": False})
        self.assertEqual(int(cv2.imread(str(self.destination / "00001" / "2.png"), 0)[0, 0]), 235)
        self.assertFalse((self.destination / "previous").exists())
        self.assertEqual(self.engine.corridorkey_cutout_frames, [])

    def test_combined_matte_remains_visible_as_object_zero(self):
        self.engine.settings_mgr.get_session_setting = lambda key, default: {"selected_object_id": 2, "matany_combined": True}.get(key, default)
        self.runtime.matte.side_effect = self.emit
        result = self.engine._run_matanyone_e(service.Job("matting"))
        self.assertEqual(self.engine.core.load_masks_for_frame.call_args.kwargs["object_id_filter"], None)
        self.assertTrue(result["combined"])
        self.assertTrue((self.destination / "00000" / "0.png").is_file())
        self.assertTrue(self.engine.points[-1]["synthetic"])

    def test_empty_seed_missing_index_and_cancellation_preserve_previous_matte(self):
        self.engine.core.load_masks_for_frame.return_value = np.zeros_like(self.mask)
        with self.assertRaisesRegex(service.ApiError, "frame 1"):
            self.engine._run_matanyone_e(service.Job("matting"))
        self.runtime.matte.assert_not_called()
        self.engine.core.load_masks_for_frame.return_value = self.mask

        def missing_index(*args):
            self.emit(*args)
            (args[2] / "00001.png").replace(args[2] / "00002.png")

        self.runtime.matte.side_effect = missing_index
        with self.assertRaisesRegex(RuntimeError, "every source frame"):
            self.engine._run_matanyone_e(service.Job("matting"))
        self.runtime.matte.side_effect = lambda *args: setattr(args[-1], "cancelled", True)
        self.assertEqual(self.engine._run_matanyone_e(service.Job("matting")), {"cancelled": True})
        self.assertTrue((self.destination / "previous").is_file())

    def test_api_requires_explicit_acceptance_and_windows_cuda(self):
        with self.assertRaisesRegex(service.ApiError, "Accept"):
            self.engine.setup_matanyone_e({"accept_license": "true"})
        self.engine.backend = "xpu"
        self.assertFalse(self.engine.matanyone_e_status()["supported"])
        with self.assertRaisesRegex(service.ApiError, "Windows"):
            self.engine.setup_matanyone_e({"accept_license": True})

    def test_download_retries_short_response_and_verifies_checksum(self):
        class Response(io.BytesIO):
            def __init__(self, data, status, headers=None):
                super().__init__(data)
                self.status, self.headers = status, headers or {}

        content = b"abcdefg"
        target = self.root / "checkpoint"
        with mock.patch.object(bridge.urllib.request, "urlopen", side_effect=[
            Response(content[:3], 200), Response(content[3:], 206, {"Content-Range": "bytes 3-6/7"}),
        ]) as request:
            bridge._download("https://example.com/weight", target, hashlib.sha256(content).hexdigest(),
                             service.Job("setup"), size=len(content))
            self.assertEqual(request.call_args.args[0].get_header("Range"), "bytes=3-")
        self.assertEqual(target.read_bytes(), content)
        with mock.patch.object(bridge.urllib.request, "urlopen", return_value=Response(b"bad", 200)):
            with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                bridge._download("https://example.com/weight", target, "0" * 64, service.Job("setup"), size=3)
        self.assertEqual(target.read_bytes(), content)
        self.assertFalse(target.with_suffix(".part").exists())


if __name__ == "__main__":
    unittest.main()
