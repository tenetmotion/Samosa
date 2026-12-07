"""Opt-in Windows CUDA check for the real MatAnyone-E backend and trimmed export."""

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from service import Engine, matanyone_e


def wait(engine, job, timeout=180):
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        result = engine.get_job(job["id"])
        if result["status"] not in ("queued", "running"):
            return result, round(time.perf_counter() - start, 3)
        time.sleep(0.1)
    engine.cancel_job(job["id"])
    raise TimeoutError(job["kind"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sammie", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--first-mask", required=True, type=Path)
    parser.add_argument("--compare", action="store_true", help="Also run installed MatAnyone2 weights")
    args = parser.parse_args()
    args.video, args.first_mask = args.video.resolve(), args.first_mask.resolve()
    runtime = matanyone_e.MatAnyoneERuntime(args.runtime)
    assert runtime.ready(), "Set --runtime to the parent of the installed revision directory"
    with tempfile.TemporaryDirectory(prefix="samosa-mae-smoke-") as temp:
        root = Path(temp)
        os.environ["SAMOSA_SESSION_ROOT"] = str(root / "session")
        engine = Engine(args.sammie, backend="cu130", install_root=root)
        engine._matanyone_e_runtime = lambda: runtime
        cv2, np, av = engine.cv2, engine.np, engine.av
        import torch
        capture = cv2.VideoCapture(str(args.video))
        originals = []
        for _ in range(8):
            ok, frame = capture.read()
            assert ok, "The sample must have at least eight frames"
            originals.append(frame)
        capture.release()
        first_mask = cv2.imread(str(args.first_mask), cv2.IMREAD_GRAYSCALE)
        if (first_mask is not None and first_mask.shape[1] == originals[0].shape[1]
                and 0 < originals[0].shape[0] - first_mask.shape[0] < 16):
            originals = [frame[:first_mask.shape[0]] for frame in originals]
        assert first_mask is not None and first_mask.shape == originals[0].shape[:2]
        for width, height in ((1920, 1080), (3840, 2160)):
            source = root / ("trim-%dp.mp4" % height)
            size = (width, height)
            with av.open(str(source), "w") as container:
                stream = container.add_stream("libx264", rate=24)
                stream.width, stream.height, stream.pix_fmt = width, height, "yuv420p"
                stream.options = {"preset": "ultrafast"}
                black = np.zeros((height, width, 3), dtype=np.uint8)
                for rgb in [black] * 3 + [cv2.resize(frame, size) for frame in originals] + [black] * 2:
                    for packet in stream.encode(av.VideoFrame.from_ndarray(rgb, format="bgr24")):
                        container.mux(packet)
                for packet in stream.encode():
                    container.mux(packet)
            state = engine.load_media(str(source), source_start=3 / 24, source_end=11 / 24)
            assert (state["source_start_frame"], state["source_end_frame_exclusive"], state["total_frames"]) == (3, 11, 8)
            decoded = cv2.imread(str(Path(engine.core.frames_dir) / "00000.png"))
            assert decoded.mean() > 10, "The first decoded trim frame must not be the black lead-in"
            seed = cv2.resize(first_mask, size, interpolation=cv2.INTER_NEAREST)
            seed_dir = Path(engine.core.mask_dir) / "00000"
            seed_dir.mkdir()
            assert cv2.imwrite(str(seed_dir / "0.png"), seed)
            engine.points = [{"object_id": 0, "frame": 0, "x": width // 2, "y": height // 2, "positive": True}]
            engine.update_settings({"matany_model": matanyone_e.MODEL, "selected_object_id": 0, "matany_combined": False})
            job, elapsed = wait(engine, engine.run_matting())
            assert job["status"] == "complete", job
            assert job["result"]["frames"] == 8, job
            alpha = [cv2.imread(str(Path(engine.core.matting_dir) / ("%05d/0.png" % index)), 0) for index in range(8)]
            assert all(frame is not None and frame.shape == (height, width) and 0 < frame.mean() < 255 for frame in alpha)
            assert np.any(alpha[0] != alpha[-1]), "The sample's matte should change over time"
            export, _ = wait(engine, engine.export({"output_type": "Matting-Matte", "format": "png", "object_id": 0, "output_dir": str(root)}))
            assert export["status"] == "complete" and export["result"]["frame_count"] == 8, export
            assert export["result"]["fps"] == 24 and export["result"]["trimmed"], export
            assert abs(export["result"]["source_start_time"] - 3 / 24) < 1e-8, export
            report = {"height": height, "matanyone_e_seconds_total": elapsed, **job["result"]}
            if args.compare:
                torch.cuda.empty_cache()
                torch.cuda.reset_peak_memory_stats()
                engine.update_settings({"matany_model": "MatAnyone2", "matany_res": 0})
                baseline, duration = wait(engine, engine.run_matting())
                report.update(matanyone2_status=baseline["status"], matanyone2_seconds_total=duration,
                              matanyone2_peak_cuda_bytes=torch.cuda.max_memory_allocated())
                if baseline["status"] != "complete":
                    report["matanyone2_message"] = baseline["message"]
            print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
