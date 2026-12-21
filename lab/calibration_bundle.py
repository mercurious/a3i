"""C3 runtime identity for read-only discovery and private staging.

Hash the installed programs, their complete library set (including the CPU
variants not selected here), and the files defining their launch policy.
No machine setup, model reads or execution. Missing inputs mean unknown.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
BIN = Path("lab/llama-paced/bin")
SERVER = BIN / "llama-server"
GOVERNOR = Path("governor/target/release/a3i-governor")
INPUTS = (SERVER, GOVERNOR, Path("systemd/a3i-presets"), Path("systemd/a3i-llama.service"),
          Path("systemd/a3i-governor.service"))


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _manifest(root):
    libraries = sorted(p.relative_to(root) for p in (root / BIN).glob("lib*.so*"))
    required = ("libggml-cpu", "libggml-base", "libllama.so", "libllama-common.so", "libllama-server-impl.so")
    if BIN / "libggml-vulkan.so" not in libraries or not all(
            any(p.name.startswith(prefix) for p in libraries) for prefix in required):
        raise ValueError("missing installed backend or server libraries")
    files = {}
    for name in (*INPUTS, *libraries):
        path = root / name
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"missing runtime input: {name}")
        if path.is_symlink():
            # Keep SONAME links, never a reference back into the installation.
            target = path.resolve(strict=True)
            if name in INPUTS or target.parent != root / BIN or BIN / target.name not in libraries:
                raise ValueError(f"unexpected runtime link: {name}")
            files[str(name)] = "link:" + target.name
        else:
            files[str(name)] = sha256(path)
    return files


def _digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def runtime_sha256():
    try:
        return _digest(_manifest(ROOT))
    except (OSError, ValueError):
        return None


def verify(root, files):
    if _manifest(root) != files or _manifest(ROOT) != files:
        raise RuntimeError("runtime changed before private startup")


def stage(root, expected, guard):
    """Approve the source AND the actual bytes at the new execution paths."""
    files = _manifest(ROOT)
    if _digest(files) != expected:
        raise RuntimeError("installed runtime changed since discovery")
    root.mkdir(mode=0o700)
    for name, digest in files.items():
        guard.check()
        dst = root / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if digest.startswith("link:"):
            dst.symlink_to(digest[5:])
        else:
            shutil.copyfile(ROOT / name, dst)
            os.chmod(dst, 0o700 if Path(name) in (SERVER, GOVERNOR) else 0o600)
    if _manifest(root) != files:
        raise RuntimeError("private runtime differs from the approved installation")
    return files
