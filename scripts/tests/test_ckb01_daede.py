"""Dae packaging contracts: real payload digests, source adaptation, rollback."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ckb01_daede", ROOT / "scripts/ckb01-daede.py")
D = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(D)


class DaedeTests(unittest.TestCase):
    def entries(self):
        entries = {name: b"payload" for name in D.REQUIRED if name != D.STAMP}
        entries["etc/config/daede"] = b"config daede 'config'\n option active_backend 'dae'\n"
        stamp = {"status": "installed", "files": {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()}}
        entries[D.STAMP] = json.dumps(stamp).encode()
        return entries

    def test_verify_uses_installed_payload_not_filename_alone(self):
        e = self.entries()
        self.assertEqual(D.verify_entries(e)["status"], "installed")
        e["usr/bin/dae"] = b"corrupted"
        with self.assertRaisesRegex(ValueError, "differs"):
            D.verify_entries(e)

    def test_daed_and_missing_geodata_are_rejected(self):
        e = self.entries(); e["usr/bin/daed"] = b"unwanted"
        with self.assertRaisesRegex(ValueError, "contains daed"):
            D.verify_entries(e)
        e = self.entries(); del e["usr/share/v2ray/geosite.dat"]
        with self.assertRaisesRegex(ValueError, "missing/empty"):
            D.verify_entries(e)

    def test_installer_adaptation_is_explicit_and_rejects_upstream_drift(self):
        original = 'FEED_BASE_URL="https://down.dllkids.xyz/openwrt-feed/daed"\nSDK="$(detect_sdk || true)"\n'
        changed = D.adapt_installer(original)
        self.assertIn("DAEDE_BUILD_FEED", changed)
        self.assertIn("DAEDE_BUILD_SDK", changed)
        with self.assertRaises(ValueError):
            D.adapt_installer(original + original)

    def test_prepare_builds_frontend_without_selecting_go_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp); cache = base / "cache"; cache.mkdir(); ow = base / "openwrt"
            image = ow / "include/kernel-build.mk"
            image.parent.mkdir(parents=True); image.write_text("define Kernel/CompileImage\n\t$(call Kernel/CompileImage/Default)\n\t$(call Kernel/CompileImage/Initramfs)\nendef\n")
            upstream = 'DEPENDS:=+luci-base +curl +ucode-mod-socket +PACKAGE_$(PKG_NAME)_dae:dae +PACKAGE_$(PKG_NAME)_daed:daed'
            files = {
                'luci-app-daede/Makefile': 'include $(INCLUDE_DIR)/package.mk\ndefine Package/$(PKG_NAME)/config\nchoice\nendchoice\nendef\n'+upstream+'\n$(CURDIR)/../dae/files/dae.config\n$(CURDIR)/../daed/files/daed.config\n',
                'luci-app-daede/root/etc/config/daede': "option active_backend 'daed'\n",
                'dae/files/dae.config': 'enabled 0\n', 'daed/files/daed.config': 'enabled 0\n',
                'scripts/install.sh': 'FEED_BASE_URL="https://down.dllkids.xyz/openwrt-feed/daed"\nSDK="$(detect_sdk || true)"\n'}
            with tarfile.open(cache / "source.tar.gz", "w:gz") as t:
                for name, data in files.items():
                    b = data.encode(); h = tarfile.TarInfo("source/" + name); h.size = len(b); t.addfile(h, io.BytesIO(b))
            with patch.object(D, "resolve_latest", return_value={"downloads": {}}) as resolve:
                D.prepare(ow, cache); D.prepare(ow, cache)
                self.assertEqual(resolve.call_count, 2)
            m = (ow / "package/ckb01/luci-app-daede/Makefile").read_text()
            self.assertIn('EXTRA_DEPENDS:=dae >=0\n', m)
            self.assertNotIn('PACKAGE_$(PKG_NAME)_daed', m)
            self.assertLess(image.read_text().index("$(CKB01_INSTALL_DAE)"), image.read_text().index("$(call Kernel/CompileImage/Initramfs,$(CKB01_BOOTSTRAP_ROOT))"))
            self.assertEqual(image.read_text().count('# CKB01 dae image preparation'), 1)
            self.assertIn('active_backend \'dae\'', (ow / 'package/ckb01/luci-app-daede/root/etc/config/daede').read_text())

    def test_advisory_failure_keeps_original_root_and_reports_missing_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp); root = p / "root"; root.mkdir(); (root / "original").write_text("unchanged")
            result = subprocess.run(['python3', str(ROOT / 'scripts/ckb01-daede.py'), 'install', '--advisory',
                '--root', str(root), '--openwrt', str(p / 'ow'), '--cache', str(p / 'cache')], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertIn('::warning', result.stdout)
            self.assertEqual((root / 'original').read_text(), 'unchanged')
            self.assertTrue((root / 'usr/share/ckb01-daede/INSTALL-FAILED.txt').exists())

    def test_live_manifest_and_newest_geo(self):
        manifest = "dae=dae-9-r1.apk\ndae_sha256=" + "a"*64 + "\ndaed=daed-9-r1.apk"
        listing = "v2ray-geoip-9-r1.apk v2ray-geoip-10-r1.apk v2ray-geosite-8-r2.apk v2ray-geosite-ir-11-r1.apk"
        with patch.object(D.subprocess, 'check_output', return_value='b'*40), \
                patch.object(D, 'get_text', side_effect=[manifest, listing]), \
                patch.object(D, 'download', side_effect=lambda u, d, sha: (u, sha)):
            lock = D.resolve_latest(Path('cache'))
        self.assertEqual(set(lock['downloads']), {'source.tar.gz', 'dae-9-r1.apk',
            'v2ray-geoip-10-r1.apk', 'v2ray-geosite-8-r2.apk'})
        self.assertEqual(lock['downloads']['dae-9-r1.apk'][1], 'a'*64)
        self.assertTrue(lock['downloads']['source.tar.gz'][0].endswith('b'*40))

    def test_download_replaces_cached_file_and_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "dae.apk"
            dest.write_bytes(b"old")
            with patch.object(D, "run", side_effect=lambda *a: a[-2].write_bytes(b"new")):
                with self.assertRaises(ValueError):
                    D.download("url", dest, "0"*64)
                D.download("url", dest, hashlib.sha256(b"new").hexdigest())
                self.assertEqual(dest.read_bytes(), b"new")

    def test_install_rejects_debug_info_btf_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ow = base / "openwrt"
            cache = base / "cache"
            root = base / "root"
            cache.mkdir()
            root.mkdir()
            (cache / "lock.json").write_text(json.dumps({"downloads": {}}))
            kdir = ow / "build_dir/target-aarch64/linux-qualcommax_ipq807x/linux-6.18.64"
            kdir.mkdir(parents=True)
            (kdir / ".config").write_text("\n".join([
                "CONFIG_DEBUG_INFO_BTF=y",
                "CONFIG_DEBUG_INFO_BTF_MODULES=y",
                "CONFIG_BPF_SYSCALL=y",
                "CONFIG_BPF_JIT=y",
                "CONFIG_BPF_STREAM_PARSER=y",
                "CONFIG_NET_SOCK_MSG=y",
                "CONFIG_CGROUP_BPF=y",
                "CONFIG_XDP_SOCKETS=y",
            ]) + "\n")
            with self.assertRaisesRegex(ValueError, "DEBUG_INFO_BTF_MODULES"):
                D.install(ow, cache, root)


if __name__ == '__main__':
    unittest.main()
