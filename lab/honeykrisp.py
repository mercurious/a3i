#!/usr/bin/env python3
"""Build B7's private Honeykrisp pair: python3 honeykrisp.py

Only the two A2 source revisions, with the archive digests recorded before A2.
Never install into /usr or select a Vulkan driver. The two ICDs and hashes are in
../deps/b7/drivers.json. A changed recipe gets a different pair of prefixes.
"""
import hashlib
import json
import os
import pathlib
import subprocess
import tempfile

import mesa
import run

ROOT = run.LAB.parent / "deps/b7"
REVS = {"base": "7cda7850edd103ace21aac37d416d2fdf7a282e1",
        "pr6": "f852e0958ec85bdfb77239c2912abaff3ab227a4"}
FLAGS = """--buildtype=release -Db_ndebug=true -Dvulkan-drivers=asahi -Dgallium-drivers=
-Dplatforms= -Dvulkan-layers= -Dopengl=false -Dgles1=disabled -Dgles2=disabled -Degl=disabled
-Dgbm=disabled -Dglx=disabled -Dllvm=enabled -Dshared-llvm=enabled -Dvalgrind=disabled
-Dbuild-tests=false --libdir=lib""".split()


def archive(rev):
    name = f"{rev}.tar.gz"
    recorded = (mesa.RES / "preconditions.txt").read_text().splitlines()
    expected, = [line.split()[0] for line in recorded if line.endswith(f"  deps/a2/{name}")]
    path = mesa.PREFIX / name
    if not path.is_file():
        path = ROOT / name
    if not path.is_file():
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            part = pathlib.Path(tmp) / name
            subprocess.run(["curl", "-fLsS", f"https://codeload.github.com/omacom/mesa/tar.gz/{rev}",
                            "-o", part], check=True)
            if run.sha256(part) != expected:
                raise RuntimeError(f"{name}: download differs from A2")
            part.rename(path)
    elif run.sha256(path) != expected:
        raise RuntimeError(f"{path}: SHA-256 differs from A2")
    return path, expected


def tools():
    # A2 unpacked missing -devel packages here. On a fresh checkout the normal
    # build dependencies on PATH and pkg-config's default search path suffice.
    env = dict(os.environ, CC="/usr/bin/clang", CXX="/usr/bin/clang++")
    env.pop("DESTDIR", None)
    usr = mesa.PREFIX / "sys/usr"
    for key, path in [("PATH", usr / "bin"), ("PATH", mesa.PREFIX / "venv/bin"),
                      ("CPATH", usr / "include"), ("CPATH", usr / "include/libdrm"),
                      ("LIBRARY_PATH", usr / "lib64"), ("PKG_CONFIG_PATH", usr / "lib64/pkgconfig")]:
        if path.is_dir():
            env[key] = os.pathsep.join(filter(None, [str(path), env.get(key)]))
    if (usr / "bin/llvm-config").exists():
        env["LLVM_CONFIG"] = str(usr / "bin/llvm-config")
    return env


def driver(prefix):
    icd = prefix / mesa.ICD
    lib = prefix / "lib/libvulkan_asahi.so"
    if json.loads(icd.read_text())["ICD"]["library_path"] != str(lib):
        raise RuntimeError(f"{icd}: expected {lib}")
    return {"icd": str(icd), "library": str(lib), "sha256": run.sha256(lib)}


def build():
    ROOT.mkdir(parents=True, exist_ok=True)
    env = tools()
    sources = {arm: archive(rev) for arm, rev in REVS.items()}
    versions = {exe: subprocess.check_output([exe, "--version"], env=env, text=True).splitlines()[0]
                for exe in (env["CC"], env["CXX"], "meson", "llvm-config")}
    recipe = dict(revisions=REVS, archives={k: v[1] for k, v in sources.items()}, flags=FLAGS,
                  versions=versions, build_env={k: env[k] for k in ("CFLAGS", "CXXFLAGS", "LDFLAGS",
                  "CPATH", "LIBRARY_PATH", "PKG_CONFIG_PATH", "LLVM_CONFIG") if k in env})
    key = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()[:16]
    root = ROOT / f"mesa-{key}"
    root.mkdir(exist_ok=True)
    drivers = {}
    for arm, rev in REVS.items():
        prefix = root / arm
        stamp = root / f"{arm}.json"
        if stamp.exists():
            if driver(prefix) != json.loads(stamp.read_text()):
                raise RuntimeError(f"{prefix}: driver changed since build")
            print(f"{arm}: verified {prefix}", flush=True)
        else:
            print(f"{arm}: building {rev} in {root}", flush=True)
            # Never use a previously edited source tree or an existing Meson
            # install plan. The prefix is fixed before the ICD is generated.
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                src = pathlib.Path(tmp) / f"mesa-{rev}"
                obj = pathlib.Path(tmp) / "build"
                subprocess.run(["tar", "xzf", sources[arm][0], "-C", tmp], check=True)
                arm_env = dict(env, MESA_GIT_SHA1_OVERRIDE=rev)
                subprocess.run(["meson", "setup", obj, src, f"--prefix={prefix}", *FLAGS],
                               env=arm_env, check=True)
                subprocess.run(["nice", "-n", "12", "ninja", "-C", obj, "-j6", "install"],
                               env=arm_env, check=True)
            stamp.write_text(json.dumps(driver(prefix), indent=1))
        drivers[arm] = json.loads(stamp.read_text())
    manifest = dict(recipe, prefix=str(root), drivers=drivers)
    (ROOT / "drivers.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps(drivers, indent=1))


if __name__ == "__main__":
    build()
