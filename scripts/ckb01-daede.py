#!/usr/bin/env python3
"""Live dae installer integration. QEMU runs userspace, never the target kernel.

The image hook installs into a disposable copy. Native kmods/libraries come
from this OpenWrt build; apk has no network repositories during installation.
"""
import argparse
import hashlib
import http.server
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import threading

BUILDER = Path(__file__).resolve().parents[1]
REPO = "kenzok8/openwrt-daede"
FEED = "https://down.dllkids.xyz/openwrt-feed"
STAMP = "usr/share/ckb01-daede/build.json"
REQUIRED = ("usr/bin/dae", "etc/init.d/dae", "etc/config/dae", "etc/config/daede",
            "usr/share/luci/menu.d/luci-app-daede.json",
            "usr/share/rpcd/acl.d/luci-app-daede.json",
            "www/luci-static/resources/view/daede/dae.js",
            "usr/share/v2ray/geoip.dat", "usr/share/v2ray/geosite.dat", STAMP)


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def download(url, dest, expected=None):
    part = dest.with_suffix(dest.suffix + ".part")
    run("curl", "-fsSL", "--retry", "3", "--connect-timeout", "20",
        "--max-time", "600", "--output", part, url)
    sha = digest(part)
    if expected and sha != expected:
        part.unlink()
        raise ValueError(f"Download hash mismatch: {dest.name}")
    part.replace(dest)
    return {"url": url, "sha256": sha}


def get_text(url):
    return subprocess.check_output(["curl", "-fsSL", "--retry", "3", "--max-time", "90", url], text=True)


def resolve_latest(cache):
    # Resolve once per build. The guest consumes precisely this snapshot.
    sdk, arch = "25.12", "aarch64_cortex-a53"
    commit = subprocess.check_output(["git", "ls-remote", "--exit-code",
        f"https://github.com/{REPO}.git", "refs/heads/main"], text=True).split()[0]
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Invalid main revision")
    core = f"{FEED}/daed/{sdk}/{arch}/"
    geo = f"{FEED}/{sdk}/{arch}/"
    manifest = dict(line.split("=", 1) for line in get_text(core + "manifest-daede.txt").splitlines() if "=" in line)
    name, sha = manifest["dae"], manifest["dae_sha256"]
    if not re.fullmatch(r"dae-[0-9][a-zA-Z0-9._+-]*\.apk", name) or not re.fullmatch("[0-9a-f]{64}", sha):
        raise ValueError("Invalid upstream dae manifest")
    listing = get_text(geo)
    files = {"source.tar.gz": (f"https://codeload.github.com/{REPO}/tar.gz/{commit}", None),
             name: (core + name, sha)}
    for pkg in ("v2ray-geoip", "v2ray-geosite"):
        candidates = re.findall(rf"{pkg}-[0-9][a-zA-Z0-9._+-]*\.apk", listing)
        if not candidates:
            raise ValueError(f"Missing {pkg} in upstream feed")
        latest = max(candidates, key=lambda f: tuple(map(int, re.findall(r"\d+", f))))
        files[latest] = (geo + latest, None)
    print(f"CKB01 dae upstream {commit}: {list(files)}", flush=True)
    downloads = {f: download(url, cache / f, expected) for f, (url, expected) in files.items()}
    return {"source_commit": commit, "sdk": sdk, "arch": arch, "downloads": downloads}


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Upstream integration changed: {old[:80]}")
    return text.replace(old, new, 1)


def adapt_installer(text):
    text = once(text, 'FEED_BASE_URL="https://down.dllkids.xyz/openwrt-feed/daed"',
                'FEED_BASE_URL="${DAEDE_BUILD_FEED:?build feed required}"')
    text = once(text, 'SDK="$(detect_sdk || true)"',
                'SDK="${DAEDE_BUILD_SDK:?build SDK required}"')
    # The local cache serves the actual core and the locally built dae-only
    # LuCI package. It deliberately contains no foreign-kernel BTF package.
    return text


def prepare(openwrt, cache):
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "lock.json").unlink(missing_ok=True)
    lock = resolve_latest(cache)
    source = cache / "source"
    if source.exists():
        shutil.rmtree(source)
    source.mkdir(parents=True, exist_ok=True)
    with tarfile.open(cache / "source.tar.gz") as archive:
        prefix = archive.getmembers()[0].name.split("/")[0] + "/"
        members = []
        for member in archive.getmembers():
            if not member.name.startswith(prefix):
                continue
            member.name = member.name[len(prefix):]
            if member.name:
                members.append(member)
        archive.extractall(source, members=members, filter="data")
    package = openwrt / "package/ckb01/luci-app-daede"
    shutil.rmtree(package, ignore_errors=True)
    shutil.copytree(source / "luci-app-daede", package)
    makefile = (package / "Makefile").read_text()
    begin = makefile.index("define Package/$(PKG_NAME)/config")
    end = makefile.index("endef", begin) + len("endef")
    makefile = makefile[:begin] + makefile[end:]
    makefile = once(makefile,
                    "DEPENDS:=+luci-base +curl +ucode-mod-socket +PACKAGE_$(PKG_NAME)_dae:dae +PACKAGE_$(PKG_NAME)_daed:daed",
                    "DEPENDS:=+luci-base +curl +ucode-mod-socket\n\tEXTRA_DEPENDS:=dae >=0")
    # APK FormatDepends requires a single-word version constraint. >=0 accepts
    # the freshly resolved release without pinning or selecting a source core.
    # Runtime metadata requires dae; EXTRA_DEPENDS avoids selecting/compiling
    # a second Go backend. This package is built (=m), installed by QEMU later.
    makefile = makefile.replace("include $(INCLUDE_DIR)/package.mk",
                                "PKG_BUILD_DEPENDS:=luci-base/host\ninclude $(INCLUDE_DIR)/package.mk")
    for backend in ("dae", "daed"):
        makefile = makefile.replace(f"$(CURDIR)/../{backend}/files/{backend}.config",
                                    f"$(CURDIR)/backend-defaults/{backend}.config")
        dest = package / "backend-defaults" / f"{backend}.config"
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(source / backend / "files" / f"{backend}.config", dest)
    (package / "Makefile").write_text(makefile)
    config = package / "root/etc/config/daede"
    config.write_text(once(config.read_text(), "active_backend 'daed'", "active_backend 'dae'"))
    # The hook executes after package/install but before BOTH targz and
    # embedded initramfs construction. No package/install rerun can erase it.
    kernel_make = openwrt / "include/kernel-build.mk"
    text = kernel_make.read_text()
    marker = "# CKB01 dae image preparation"
    if marker not in text:
        # Image/Prepare is too late: .image already embeds the initramfs.
        anchor = "define Kernel/CompileImage\n\t$(call Kernel/CompileImage/Default)\n"
        hook = (f"{marker}\n"
                "ifeq ($(CONFIG_TARGET_qualcommax_ipq807x_DEVICE_oppo_ckb01),y)\n"
                f"CKB01_INSTALL_DAE = python3 '{BUILDER}/scripts/ckb01-daede.py' install --advisory "
                f"--openwrt '$(TOPDIR)' --cache '{cache}' --root '$(TARGET_DIR)'\n"
                f"CKB01_BOOTSTRAP_ROOT = $(KERNEL_BUILD_DIR)/ckb01-bootstrap\n"
                f"CKB01_BUILD_BOOTSTRAP = python3 '{BUILDER}/scripts/ckb01-system-image.py' bootstrap --root '$(TARGET_DIR)' --output '$(CKB01_BOOTSTRAP_ROOT)'\n"
                "endif\n\n")
        kernel_make.write_text(once(text, anchor, hook + anchor + "\t$(CKB01_INSTALL_DAE)\n\t$(CKB01_BUILD_BOOTSTRAP)\n"))
    text = kernel_make.read_text()
    if "$(call Kernel/CompileImage/Initramfs,$(CKB01_BOOTSTRAP_ROOT))" not in text:
        kernel_make.write_text(once(text, "$(call Kernel/CompileImage/Initramfs)",
                                   "$(call Kernel/CompileImage/Initramfs,$(CKB01_BOOTSTRAP_ROOT))"))
    (cache / "install-build.sh").write_text(adapt_installer((source / "scripts/install.sh").read_text()))
    (cache / "lock.json").write_text(json.dumps(lock, indent=2) + "\n")
    (openwrt / "files/usr/share/ckb01-daede/INSTALL-FAILED.txt").unlink(missing_ok=True)


def verify_entries(entries):
    for name in REQUIRED:
        if not entries.get(name):
            raise ValueError(f"dae image missing/empty: {name}")
    if "usr/bin/daed" in entries or "etc/init.d/daed" in entries:
        raise ValueError("dae-only image contains daed")
    if b"active_backend 'dae'" not in entries["etc/config/daede"]:
        raise ValueError("LuCI is not set to the dae backend")
    stamp = json.loads(entries[STAMP])
    if stamp.get("status") != "installed":
        raise ValueError("dae installation did not finish")
    for name, expected in stamp["files"].items():
        if hashlib.sha256(entries.get(name, b"")).hexdigest() != expected:
            raise ValueError(f"dae payload differs from installed image: {name}")
    return stamp


def verify_root(root):
    names = set(REQUIRED) | {"usr/bin/daed", "etc/init.d/daed"}
    if (root / STAMP).is_file():
        names.update(json.loads((root / STAMP).read_text()).get("files", {}))
    return verify_entries({name: (root / name).read_bytes() for name in names if (root / name).is_file()})


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def install(openwrt, cache, root):
    lock = json.loads((cache / "lock.json").read_text())
    lock_sha = digest(cache / "lock.json")
    kernels = list((openwrt / "build_dir").glob("target-*/linux-qualcommax_ipq807x/linux-*/.config"))
    if len(kernels) != 1:
        raise ValueError("Cannot identify the compiled CKB01 kernel configuration")
    kernel_config = set(kernels[0].read_text().splitlines())
    for option in ("DEBUG_INFO_BTF", "BPF_SYSCALL", "BPF_JIT", "BPF_STREAM_PARSER",
                   "NET_SOCK_MSG", "CGROUP_BPF", "XDP_SOCKETS"):
        if f"CONFIG_{option}=y" not in kernel_config:
            raise ValueError(f"Compiled kernel lacks {option}")
    if "CONFIG_DEBUG_INFO_BTF_MODULES=y" in kernel_config:
        raise ValueError("Compiled kernel enabled DEBUG_INFO_BTF_MODULES (incompatible with embedded-initramfs relink)")
    sections = subprocess.check_output(["readelf", "-SW", str(kernels[0].parent / "vmlinux")], text=True)
    if ".BTF " not in sections:
        raise ValueError("Compiled kernel has no actual .BTF section")
    frontend = sorted((openwrt / "bin/packages").glob("*/*/luci-app-daede-*.apk"))
    if len(frontend) != 1:
        raise ValueError(f"Expected one locally compiled LuCI APK, got {frontend}")
    frontend_sha = digest(frontend[0])
    if (root / STAMP).exists():
        old = verify_root(root)
        if old.get("lock_sha256") == lock_sha and old.get("luci_sha256") == frontend_sha:
            print("CKB01 dae already installed and payload hashes match")
            return
    for name, item in lock["downloads"].items():
        if digest(cache / name) != item["sha256"]:
            raise ValueError(f"Cache hash mismatch: {name}")
    # This is a throw-away, complete rootfs, not a running router or host /.
    with tempfile.TemporaryDirectory(prefix=".ckb01-daede-", dir=root.parent) as tmp:
        work = Path(tmp)
        stage = work / "root"
        shutil.copytree(root, stage, symlinks=True)
        feed = work / "feed"
        target = f"{lock['sdk']}/{lock['arch']}"
        core_dir = feed / "daed" / target
        geo_dir = feed / target
        core_dir.mkdir(parents=True)
        geo_dir.mkdir(parents=True)
        manifest = []
        for name, item in lock["downloads"].items():
            if name.endswith(".apk"):
                dest = core_dir if name.startswith("dae-") else geo_dir
                shutil.copyfile(cache / name, dest / name)
                if name.startswith("dae-"):
                    manifest += [f"dae={name}", f"dae_sha256={item['sha256']}"]
        shutil.copyfile(frontend[0], core_dir / frontend[0].name)
        manifest += [f"luci-app-daede={frontend[0].name}", f"luci-app-daede_sha256={frontend_sha}"]
        (core_dir / "manifest-daede.txt").write_text("\n".join(manifest) + "\n")
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
            lambda *a, **kw: QuietHandler(*a, directory=str(feed), **kw))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        helper = BUILDER / "tools/ckb01-daede/qemu-install.sh"
        install_log = cache / "install.log"
        try:
            with install_log.open("w") as output:
                result = subprocess.run(list(map(str, (
                    "sudo", "-n", "unshare", "--mount", "--propagation", "private",
                    "bash", helper, stage, cache / "install-build.sh",
                    f"http://127.0.0.1:{server.server_port}/daed", lock["sdk"],
                    shutil.which("qemu-aarch64-static") or shutil.which("qemu-aarch64") or "/usr/bin/qemu-aarch64"
                ))), stdout=output, stderr=subprocess.STDOUT)
            if result.returncode:
                tail = "\n".join(install_log.read_text(errors="replace").splitlines()[-16:])
                raise RuntimeError(f"ARM64 dae installation exited {result.returncode}:\n{tail}")
        finally:
            server.shutdown()
            server.server_close()
            # chroot apk creates uid=0 files; return the disposable tree to
            # the build user, matching the surrounding OpenWrt staging tree.
            run("sudo", "-n", "chown", "-hR", f"{os.getuid()}:{os.getgid()}", stage)
            if install_log.exists():
                for tree in (root, stage):
                    target = tree / "usr/share/ckb01-daede/install.log"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(install_log, target)
        files = {name: digest(stage / name) for name in REQUIRED if name != STAMP}
        stamp = {"status": "installed", "source_commit": lock["source_commit"],
                 "lock_sha256": lock_sha, "luci_sha256": frontend_sha, "files": files,
                 "kernel_release": (kernels[0].parent / "include/config/kernel.release").read_text().strip(),
                 "runtime_ebpf_validation": "pending real Air 5 boot"}
        (stage / STAMP).parent.mkdir(parents=True, exist_ok=True)
        (stage / "usr/share/ckb01-daede/INSTALL-FAILED.txt").unlink(missing_ok=True)
        (stage / STAMP).write_text(json.dumps(stamp, indent=2) + "\n")
        verify_root(stage)
        backup = work / "before"
        root.rename(backup)
        try:
            stage.rename(root)
        except BaseException:
            backup.rename(root)
            raise
    print("CKB01 dae and dae-only LuCI installed before initramfs/targz packaging")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "install", "verify-root"))
    parser.add_argument("--openwrt", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--advisory", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "verify-root":
            print(json.dumps(verify_root(args.root), indent=2))
        else:
            if not args.openwrt or not args.cache:
                parser.error("--openwrt and --cache are required")
            if args.action == "prepare":
                prepare(args.openwrt.resolve(), args.cache.resolve())
            else:
                if not args.root or args.root.resolve() == Path("/"):
                    parser.error("a disposable --root is required")
                install(args.openwrt.resolve(), args.cache.resolve(), args.root.resolve())
    except Exception as exc:
        if not args.advisory:
            raise
        print(f"::warning title=CKB01 dae installation::{exc}; original rootfs retained, artifacts remain uploadable")
        base = args.root if args.root else args.openwrt / "files"
        failure = base / "usr/share/ckb01-daede/INSTALL-FAILED.txt"
        failure.parent.mkdir(parents=True, exist_ok=True)
        failure.write_text(f"dae is NOT installed successfully: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
