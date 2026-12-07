"""Opt-in installation and process boundary for MatAnyone-E."""

import hashlib
import http.client
import os
import subprocess
import urllib.error
import urllib.request
import zipfile
from collections import deque
from pathlib import Path


MODEL = "MatAnyone-E"
UPSTREAM = "https://github.com/Shuyun-Wang/MatAnyone-E"
REVISION = "6d595f0db97020634c8eb4e7e6c7e536b18d2732"
LICENSE_URL = UPSTREAM + "/blob/" + REVISION + "/LICENSE"
SOURCE_URL = "https://codeload.github.com/Shuyun-Wang/MatAnyone-E/zip/" + REVISION
SOURCE_SHA256 = "fe65ceeefa6ce56914c21377cbb8e223421bc365fb96a6f74dae650e584b8daf"
WEIGHT_URL = UPSTREAM + "/releases/download/v1.0.0/matanyone_e.pth"
WEIGHT_SHA256 = "196faa531f16065e1033e2a1b68996cbda10e9543f891e870d77b0d3a7055c8f"
WEIGHT_BYTES = 125662094
TORCH_INDEX = "https://download.pytorch.org/whl/cu132"
WORKER = Path(__file__).resolve().with_name("matanyone_e_worker.py")
DEPENDENCIES = (
    "numpy==2.2.6", "pillow==11.3.0", "opencv-python-headless==4.12.0.88",
    "hydra-core==1.3.2", "huggingface-hub==0.36.2", "av==16.0.1",
    "imageio==2.37.2", "tqdm==4.67.1",
)


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url, target, digest, job, size=None):
    if target.is_file() and _sha256(target) == digest:
        return
    part = target.with_suffix(target.suffix + ".part")
    try:
        part.unlink(missing_ok=True)
        for attempt in range(3):
            if job.cancelled:
                return
            offset = part.stat().st_size if size and part.is_file() else 0
            headers = {"Range": "bytes=%d-" % offset} if offset else {}
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=45) as source:
                    resumed = source.status == 206 and source.headers.get("Content-Range", "").startswith("bytes %d-" % offset)
                    received = offset if resumed else 0
                    with part.open("ab" if resumed else "wb") as output:
                        while not size or received < size:
                            if job.cancelled:
                                return
                            block = source.read(1024 * 1024)
                            if not block:
                                break
                            output.write(block)
                            received += len(block)
                            if size:
                                job.progress = max(job.progress, 73 + min(17, received * 17 // size))
                if size is not None and received != size:
                    raise http.client.IncompleteRead(b"", size - received)
                break
            except (urllib.error.URLError, TimeoutError, http.client.HTTPException, ConnectionError):
                if job.cancelled:
                    return
                if attempt == 2:
                    raise
        if job.cancelled:
            return
        if _sha256(part) != digest or (size is not None and part.stat().st_size != size):
            raise RuntimeError("MatAnyone-E download checksum mismatch: " + target.name)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


def _run_process(command, cwd, job, on_line=None, env=None):
    if job.cancelled:
        return
    process = subprocess.Popen(
        [str(arg) for arg in command], cwd=str(cwd), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    job.process = process
    tail = deque(maxlen=12)
    try:
        if job.cancelled and process.poll() is None:
            process.terminate()
        for line in process.stdout:
            line = line.strip()
            if line:
                tail.append(line)
                if on_line and not job.cancelled:
                    on_line(line)
        code = process.wait()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()
        job.process = None
    if code and not job.cancelled:
        raise RuntimeError("MatAnyone-E exited with code %d: %s" % (code, " | ".join(tail)))


class MatAnyoneERuntime:
    def __init__(self, root):
        self.root = Path(root).resolve() / REVISION[:7]
        self.source = self.root / "source"
        self.python = self.root / ".venv" / "Scripts" / "python.exe"
        self.checkpoint = self.root / "matanyone_e.pth"
        self.marker = self.root / "ready-v1"

    def ready(self):
        try:
            return (self.marker.is_file() and self.python.is_file()
                    and (self.source / "matanyone_e" / "inference" / "inference_core.py").is_file()
                    and self.checkpoint.stat().st_size == WEIGHT_BYTES)
        except OSError:
            return False

    def install(self, core_runtime, job):
        if self.ready():
            return
        uv_home = Path(core_runtime) / ".uv"
        uv = uv_home / "uv.exe"
        if not uv.is_file():
            raise RuntimeError("Install Samosa's core runtime before installing MatAnyone-E")
        self.root.mkdir(parents=True, exist_ok=True)
        self.marker.unlink(missing_ok=True)
        archive = self.root / "source.zip"
        job.message, job.progress = "Downloading MatAnyone-E source", 5
        _download(SOURCE_URL, archive, SOURCE_SHA256, job)
        if job.cancelled:
            return
        prefix = "MatAnyone-E-" + REVISION + "/"
        with zipfile.ZipFile(archive) as source:
            for name in source.namelist():
                if name.startswith(prefix + "matanyone_e/") or name == prefix + "LICENSE":
                    entry = Path(name[len(prefix):])
                    if entry.is_absolute() or ".." in entry.parts:
                        raise RuntimeError("Invalid MatAnyone-E source archive entry")
                    path = self.source / entry
                    if name.endswith("/"):
                        path.mkdir(parents=True, exist_ok=True)
                    else:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(source.read(name))
        env = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(uv_home / "python"), UV_CACHE_DIR=str(uv_home / "uv_cache"))
        if not self.python.is_file():
            job.message, job.progress = "Creating isolated MatAnyone-E runtime", 12
            _run_process([uv, "venv", "--python", "3.10", self.python.parents[1]], self.root, job, env=env)
        if job.cancelled:
            return
        job.message, job.progress = "Installing MatAnyone-E CUDA dependencies", 20
        pip = [uv, "pip", "install", "--python", self.python]
        _run_process([*pip, "--index", TORCH_INDEX, "torch==2.13.0+cu132",
                      "torchvision==0.28.0+cu132"], self.root, job, env=env)
        job.message, job.progress = "Installing MatAnyone-E inference dependencies", 65
        _run_process([*pip, *DEPENDENCIES], self.root, job, env=env)
        if job.cancelled:
            return
        job.message, job.progress = "Downloading MatAnyone-E checkpoint", 73
        _download(WEIGHT_URL, self.checkpoint, WEIGHT_SHA256, job, WEIGHT_BYTES)
        if job.cancelled:
            return
        job.message, job.progress = "Checking CUDA and loading verified checkpoint", 92
        _run_process([*self._worker_command(), "--probe"], self.root, job)
        if not job.cancelled:
            self.marker.write_text(REVISION, encoding="ascii")

    def _worker_command(self):
        return [self.python, "-I", "-u", WORKER, "--source", self.source, "--checkpoint", self.checkpoint]

    def matte(self, frames, mask, output, count, job):
        if not self.ready():
            raise RuntimeError("Install MatAnyone-E before running matting")
        if _sha256(self.checkpoint) != WEIGHT_SHA256:
            self.marker.unlink(missing_ok=True)
            raise RuntimeError("MatAnyone-E checkpoint checksum mismatch; reinstall the model")

        metrics = {}

        def on_line(line):
            if line.startswith("frame ") and line[6:].isdigit():
                done = int(line[6:])
                if 1 <= done <= count:
                    job.progress = 5 + done * 85 // count
                    job.message = "MatAnyone-E: frame %d of %d" % (done, count)
            elif line.startswith("metrics "):
                _, memory, elapsed = line.split()
                metrics.update(peak_cuda_bytes=int(memory), processing_seconds=float(elapsed))

        job.message, job.progress = "Loading MatAnyone-E", 5
        _run_process([*self._worker_command(), "--frames", frames, "--mask", mask,
                      "--output", output, "--count", count], self.root, job, on_line)
        return metrics
