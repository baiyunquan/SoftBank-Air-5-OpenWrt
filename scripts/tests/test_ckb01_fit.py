#!/usr/bin/env python3
"""Exercise the USB packager with real mkimage/dtc-generated FITs."""

import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import tarfile
import unittest


PACKAGER = Path(__file__).resolve().parents[1] / "ckb01-fit.py"
REQUIRED = [
    "sbin/init", "sbin/netifd", "usr/sbin/dropbear", "www/cgi-bin/luci",
    "usr/sbin/ckb01-diag", "usr/sbin/ckb01-art-backup",
    "etc/uci-defaults/99-ckb01-network",
    "usr/sbin/ckb01-leds", "lib/functions/ckb01-leds.sh",
    "etc/init.d/ckb01-leds", "etc/rc.d/S98ckb01-leds",
    "lib/modules/6.18/mhi_pci_generic.ko",
    "lib/modules/6.18/mhi_wwan_ctrl.ko",
]
WIRELESS_FILES = [
    "lib/functions/ckb01-wifi.sh", "etc/hotplug.d/firmware/10-ckb01-caldata",
    "etc/init.d/ckb01-caldata", "etc/rc.d/S09ckb01-caldata",
    "etc/init.d/ckb01-wifi", "etc/rc.d/S95ckb01-wifi", "usr/sbin/ckb01-wifi-setup",
    "usr/sbin/iw", "usr/bin/iwinfo", "usr/sbin/hostapd",
    "lib/firmware/IPQ8074/q6_fw.mdt", "lib/firmware/IPQ8074/m3_fw.mdt",
    "lib/firmware/regulatory.db",
    "lib/modules/6.18/ath11k.ko", "lib/modules/6.18/ath11k_ahb.ko",
    "lib/modules/6.18/mac80211.ko", "lib/modules/6.18/cfg80211.ko",
]
WIRELESS_FILES += [f"lib/firmware/IPQ8074/q6_fw.b{index:02d}" for index in (0, 1, 2, 3, 4, 5, 7, 8)]
WIRELESS_FILES += [f"lib/firmware/IPQ8074/m3_fw.b{index:02d}" for index in (0, 1, 2)]
BDF_PATH = "lib/firmware/ath11k/IPQ8074/hw2.0/board-2.bin"
BDF = PACKAGER.parents[1] / "devices/oppo_ckb01/files" / BDF_PATH


def cpio(paths, contents=None):
    """Build a small newc archive without depending on the packager."""
    archive = bytearray()
    for number, name in enumerate([*paths, "TRAILER!!!"], 1):
        encoded = name.encode() + b"\0"
        payload = (contents or {}).get(name, b"")
        fields = [number, 0o100755, 0, 0, 1, 0, len(payload), 0, 0, 0, 0, len(encoded), 0]
        archive += b"070701" + b"".join(f"{value:08x}".encode() for value in fields)
        archive += encoded
        archive += b"\0" * (-len(archive) % 4)
        archive += payload
        archive += b"\0" * (-len(archive) % 4)
    return bytes(archive)


class Ckb01FitTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ckb01-fit-test-")
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)

    def make_fit(self, *, upstream=False, board="oppo,ckb01", missing_module=False,
                 oversized=False, swapped_phy=False, wireless=False, bad_bdf=False, missing_segment=False,
                 compressed_initramfs=False, modem=False, stale_bootstrap=False, dwc_msi=False, missing_diag=False,
                 wrong_status_led=False, missing_console=False, acceleration=False, missing_nss=False, bad_nss_memory=False, daede=False,
                 wildcard_hb_fw=False, missing_usb_vbus=False):
        paths = [name for name in REQUIRED if not (missing_module and name.endswith("mhi_wwan_ctrl.ko"))]
        contents = {}
        if wireless:
            paths += [*WIRELESS_FILES, BDF_PATH]
            contents = {name: b"test payload" for name in WIRELESS_FILES}
            contents[BDF_PATH] = b"wrong BDF" if bad_bdf else BDF.read_bytes()
            if missing_segment:
                paths.remove("lib/firmware/IPQ8074/q6_fw.b08")
        if modem:
            modem_paths = ["usr/sbin/ckb01-modem", "usr/bin/qmicli", "usr/libexec/qmi-proxy",
                           "lib/netifd/proto/ckb01_qmi.sh", "lib/netifd/ckb01-update",
                           "usr/sbin/ckb01-session", "usr/sbin/ckb01-modem-wait", "usr/sbin/ckb01-mhi-debug",
                           "etc/init.d/ckb01-modem", "etc/rc.d/S96ckb01-modem",
                           "etc/init.d/ckb01-heartbeat", "etc/rc.d/S14ckb01-heartbeat",
                           "usr/sbin/uhttpd", "usr/share/ckb01-modem/heartbeat/index.html",
                           "etc/uci-defaults/98-ckb01-heartbeat",
                           "usr/share/ckb01-modem/mbn-sha256.json",
                           "usr/share/ckb01-modem/endpoint-evidence.json",
                           "usr/share/luci/menu.d/luci-app-ckb01-modem.json",
                           "www/luci-static/resources/view/ckb01/cell.js",
                           "www/luci-static/resources/view/ckb01/radio.js",
                           "www/luci-static/resources/protocol/ckb01_qmi.js",
                           "etc/init.d/ckb01-radio", "etc/rc.d/S98ckb01-radio"]
            modem_paths += [f"usr/lib/{lib}.so.1" for lib in ("libqmi-glib", "libqrtr-glib", "libjson-c", "libglib-2.0", "libgio-2.0", "libgobject-2.0")]
            modem_paths += [f"lib/modules/6.18/{module}.ko" for module in ("mhi_net", "qrtr-mhi", "qrtr", "rmnet")]
            modem_paths += ['usr/sbin/ckb01-modemd','etc/init.d/ckb01-console','etc/rc.d/S99ckb01-console',
                            'etc/config/ckb01-console','usr/sbin/ckb01-sms-backup','lib/upgrade/keep.d/ckb01-console',
                            'usr/share/rpcd/acl.d/luci-app-ckb01-modem.json',
                            *['www/luci-static/resources/ckb01/'+x for x in ('api.js','widgets.js','console.css')],
                            *['www/luci-static/resources/view/ckb01/'+x+'.js' for x in ('overview','signal','sms')]]
            modem_paths += [f'usr/lib/{x}.so.1' for x in ('libsqlite3','libubus','libubox','libblobmsg_json')]
            if missing_console:modem_paths.remove('usr/sbin/ckb01-modemd')
            paths += modem_paths
            contents.update({name: b"test modem payload" for name in modem_paths})
            modem_files = PACKAGER.parents[1] / 'packages/ckb01-modem/files'
            for installed, source in [('usr/sbin/ckb01-modem-wait','ckb01-modem-wait'),
                                      ('usr/sbin/ckb01-mhi-debug','ckb01-mhi-debug'),
                                      ('lib/netifd/proto/ckb01_qmi.sh','ckb01_qmi.sh'),
                                      ('usr/share/ckb01-modem/endpoint-evidence.json','endpoint-evidence.json'),
                                      ('etc/init.d/ckb01-console','ckb01-console-init'),
                                      ('etc/config/ckb01-console','ckb01-console.config'),
                                      ('usr/sbin/ckb01-sms-backup','ckb01-sms-backup'),
                                      ('lib/upgrade/keep.d/ckb01-console','ckb01-console.keep')]:
                contents[installed] = (modem_files/source).read_bytes()
            if stale_bootstrap:
                contents['usr/sbin/ckb01-modem-wait'] = b'#!/bin/sh\nifup cellular\n'
            # Keep the existing modem fixture aligned with the actual installed
            # OEM paths and immutable vendor hashes; no guessed global libraries.
            oem = PACKAGER.parents[1] / "packages/ckb01-oem-tools"
            oem_paths = ["usr/bin/oatprsync", "usr/bin/adb", "usr/libexec/timeout-coreutils",
                         "usr/sbin/ckb01-oem", "usr/sbin/ckb01-adb", "lib/functions/ckb01-oem.sh",
                         "usr/lib/ckb01-oem/adb-control.sh", "usr/share/ckb01-oem/adb-tcp-property.so",
                         "usr/share/ckb01-oem/adb-payload.json", "usr/share/ckb01-oem/runtime-provenance.json",
                         "usr/sbin/ckb01-diag-efs", "usr/libexec/ckb01-diag-reader",
                         "usr/lib/ckb01-oem/diag-route-control.sh", "etc/init.d/ckb01-diag-route",
                         "etc/rc.d/S97ckb01-diag-route", "etc/rc.d/K10ckb01-diag-route"]
            if missing_diag:
                oem_paths.remove("usr/libexec/ckb01-diag-reader")
            paths += oem_paths
            contents.update({name: b"OEM fixture" for name in oem_paths})
            for installed, source in [("usr/sbin/ckb01-diag-efs", "ckb01-diag-efs"),
                                      ("usr/lib/ckb01-oem/diag-route-control.sh", "diag-route-control.sh"),
                                      ("etc/init.d/ckb01-diag-route", "ckb01-diag-route-init")]:
                contents[installed] = (oem / "files" / source).read_bytes()
            contents["usr/share/ckb01-oem/adb-tcp-property.so"] = (oem / "payload/adb-tcp-property.so").read_bytes()
            with tarfile.open(oem / "vendor/runtime.tar.gz") as runtime:
                for entry in runtime.getmembers():
                    if entry.isfile():
                        name = "usr/lib/ckb01-oem/runtime/" + entry.name
                        paths.append(name)
                        contents[name] = runtime.extractfile(entry).read()
        if acceleration:
            acceleration_files = [
                'etc/init.d/nss-wifi', 'etc/rc.d/S19nss-wifi',
                'usr/share/nss-wifi/flowtable.sh', 'etc/uci-defaults/90-nss-wifi-flowtable',
                'etc/init.d/zram', 'etc/rc.d/S15zram',
                'lib/firmware/qca-nss0-retail.bin', 'lib/firmware/qca-nss0-retail-12.5.bin',
                *[f'lib/modules/6.18/{name}.ko' for name in
                  ('nss-wifi-drv','tun','nft_tproxy','nft_socket','zram')],
            ]
            paths += acceleration_files
            contents.update({name: b'acceleration payload' for name in acceleration_files})
            for name in ('etc/config/nss-wifi', 'etc/hotplug.d/iface/95-ckb01-nss-flowtable',
                         'etc/hotplug.d/net/30-ckb01-mhi-irq'):
                paths.append(name)
                contents[name]=(PACKAGER.parents[1]/'devices/oppo_ckb01/files'/name).read_bytes()
            if missing_nss:
                paths.remove('lib/modules/6.18/nss-wifi-drv.ko')
        if daede:
            spec = importlib.util.spec_from_file_location("ckb01_daede", PACKAGER.with_name("ckb01-daede.py"))
            integration = importlib.util.module_from_spec(spec); spec.loader.exec_module(integration)
            payloads = {name: b'dae test payload' for name in integration.REQUIRED if name != integration.STAMP}
            payloads['etc/config/daede'] = b"option active_backend 'dae'\n"
            payloads[integration.STAMP] = json.dumps({'status':'installed','files':{name:hashlib.sha256(data).hexdigest() for name,data in payloads.items()}}).encode()
            paths += list(payloads) + ['lib/modules/6.18/'+name+'.ko' for name in ('cls_bpf','act_bpf','veth')]
            contents.update(payloads)
        if upstream:
            paths = [path for path in paths if "ckb01" not in path]
            hotplug = "etc/hotplug.d/firmware/11-ath11k-caldata"
            hb_defaults = "etc/uci-defaults/98-ckb01-heartbeat"
            paths += [hotplug, "usr/sbin/ckb01-heartbeat", "etc/init.d/ckb01-heartbeat",
                      "etc/rc.d/S14ckb01-heartbeat", hb_defaults,
                      "usr/bin/qmicli", "usr/libexec/qmi-proxy", "lib/modules/6.18/mhi_net.ko",
                      "lib/modules/6.18/qrtr-mhi.ko", "lib/modules/6.18/rmnet.ko"]
            contents[hotplug] = (
                b'oppo,ckb01)\n'
                b'caldata_extract "0:art" 0x1000 0x20000\n'
                b'ath11k_patch_mac 02:00:00:00:00:02 0\n'
                b'ath11k_set_macflag\n'
            )
            contents[hb_defaults] = (
                b"set firewall.ckb01_heartbeat.src='*'\n" if wildcard_hb_fw
                else b"if [ -f /etc/config/firewall ]; then\n"
                     b"set firewall.sdx55=zone\n"
                     b"set firewall.ckb01_heartbeat.src='sdx55'\n"
                     b"fi\n"
            )
        archive = cpio(paths, contents)
        if compressed_initramfs:
            archive = subprocess.run(["zstd", "-q", "-c"], input=archive, capture_output=True,
                                     check=True).stdout
        self.initramfs = self.work / "initramfs_data.cpio"
        self.initramfs.write_bytes(archive)
        image = bytearray(64)
        image[56:60] = b"ARM\x64"
        image += archive
        if oversized:
            image += b"\0" * (0x3000000 - len(image))
        struct.pack_into("<Q", image, 16, len(image))
        self.payload = gzip.compress(image, mtime=0)
        (self.work / "kernel.gz").write_bytes(self.payload)
        phy = "phy9" if swapped_phy else "phy8"
        led_map = [("wifi-green", "green:wlan", 3), ("sim-red", "red:sim", 11),
                   ("sim-green", "green:sim", 14), ("status-green", "green:status", 43 if wrong_status_led else 16),
                   ("mobile-red", "red:mobile", 42), ("mobile-green", "green:mobile", 43),
                   ("mobile-blue", "blue:mobile", 18), ("signal1-blue", "blue:signal1", 0),
                   ("signal2-blue", "blue:signal2", 19), ("signal3-blue", "blue:signal3", 20),
                   ("signal-red", "red:signal", 51)]
        nss_memory = 'nss_mem: memory@40000000 { reg = <0 0x40000000 0 0x1000000>; no-map; };' if acceleration and not bad_nss_memory else ''
        nss_nodes = '''nss-common { compatible = "qcom,nss-common"; memory-region = <&nss_mem>; };
        nss@40000000 { compatible = "qcom,nss"; qcom,id = <0>; qcom,load-addr = <0x40000000>; };
        nss@40800000 { compatible = "qcom,nss"; qcom,id = <1>; status = "disabled"; };''' if acceleration and not bad_nss_memory else ''
        leds = "\n".join(f'{"led-" if upstream else ""}{name} {{ label = "{label}"; gpios = <&tlmm {pin} 0>; }};'
                         for name, label, pin in led_map)
        if upstream:
            for _, label, _ in led_map:
                color, role = label.split(":")
                attrs = f'color = <{["", "red", "green", "blue"].index(color)}>;'
                if role.startswith("signal"):
                    if role[-1].isdigit():
                        attrs += f" function-enumerator = <{role[-1]}>;"
                    role = "indicator"
                leds = leds.replace(f'label = "{label}";', f'{attrs} function = "{role}";')
        usb_power_nodes = ""
        if upstream and not missing_usb_vbus:
            usb_power_nodes = '''
    vreg_usb_5v_dcdc: regulator-usb-5v-dcdc {
        compatible = "regulator-fixed";
        regulator-name = "usb_5v_dcdc";
        gpios = <&tlmm 12 0>;
        enable-active-high;
        regulator-boot-on;
    };
    vreg_usb_5v_vbus: regulator-usb-5v-vbus {
        compatible = "regulator-fixed";
        regulator-name = "usb_5v_vbus";
        gpios = <&tlmm 4 0>;
        enable-active-high;
        vin-supply = <&vreg_usb_5v_dcdc>;
        regulator-always-on;
        regulator-boot-on;
    };'''
        uart3_pinctrl = 'blsp1_uart3_pins: blsp1-uart3-state { pins = "gpio48", "gpio49"; function = "blsp2_uart"; };' if upstream else ''
        uart3_node = 'serial@78b1000 { pinctrl-0 = <&blsp1_uart3_pins>; pinctrl-names = "default"; status = "okay"; };' if upstream else ''
        (self.work / "board.dts").write_text(f'''/dts-v1/;
/ {{
    model = "OPPO CKB01 (SoftBank Air 5)";
    compatible = "{board}", "qcom,ipq8074";
    #address-cells = <2>; #size-cells = <2>;
    {'' if upstream else 'qcom,board-id = <8 0>;'}
    leds {{ compatible = "gpio-leds"; {leds} }};
    {usb_power_nodes}
    memory@40000000 {{ device_type = "memory"; reg = <0 0x40000000 0 0x20000000>; }};
    reserved-memory {{
        #address-cells = <2>; #size-cells = <2>; ranges;
        {nss_memory}
        wcnss@4b000000 {{ reg = <0 0x4b000000 0 0x3700000>; no-map; }};
        q6-etr@4e700000 {{ reg = <0 0x4e700000 0 0x100000>; no-map; }};
        m3@4e800000 {{ reg = <0 0x4e800000 0 0x100000>; no-map; }};
    }};
    soc@0 {{
        #address-cells = <1>; #size-cells = <1>; ranges;
        {nss_nodes}
        tlmm: pinctrl@1000000 {{ reg = <0x1000000 0x300000>; gpio-controller; #gpio-cells = <2>; {uart3_pinctrl} }};
        {uart3_node}
        interrupt-controller@b000000 {{
            #address-cells = <1>; #size-cells = <1>;
            ranges = <0 0xb00a000 0xffd>;
            msi: v2m@0 {{ compatible = "arm,gic-v2m-frame"; reg = <0 0xffd>; msi-controller; #msi-cells = <0>; }};
        }};
        pcie@20000000 {{ {'msi-parent = <&msi>;' if not dwc_msi else ''} }};
        wifi@c0000000 {{
            compatible = "qcom,ipq8074-wifi"; reg = <0xc000000 0x2000000>;
            status = "{'okay' if wireless else 'disabled'}";
            qcom,ath11k-fw-memory-mode = <1>;
            {"qcom,calibration-variant" if upstream else "qcom,ath11k-calibration-variant"} = "OPPO-CKB01";
        }};
        mdio@90000 {{
            reset-gpios = <&tlmm 37 1>;
            reg = <0x90000 0x64>;
            #address-cells = <1>; #size-cells = <0>;
            ethernet-phy-package@8 {{
                reg = <8>; #address-cells = <1>; #size-cells = <0>;
                compatible = "qcom,qca8075-package";
                phy8: ethernet-phy@8 {{ reg = <8>; }};
                phy9: ethernet-phy@9 {{ reg = <9>; }};
            }};
        }};
        ppe@3a000000 {{
            reg = <0x3a000000 0x900000>;
            ports {{
                #address-cells = <1>; #size-cells = <0>;
                port@1 {{ reg = <1>; label = "wan"; phy-mode = "psgmii"; phy-handle = <&{phy}>; }};
                port@2 {{ reg = <2>; label = "lan"; phy-mode = "psgmii"; phy-handle = <&phy9>; }};
            }};
        }};
    }};
}};
''')
        subprocess.run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", str(self.work / "board.dtb"),
                        str(self.work / "board.dts")], check=True, capture_output=True)
        (self.work / "image.its").write_text('''/dts-v1/;
/ {
    description = "CKB01 test fixture"; #address-cells = <1>;
    images {
        kernel@1 {
            data = /incbin/("kernel.gz"); type = "kernel"; arch = "arm64"; os = "linux";
            compression = "gzip"; load = <0x41000000>; entry = <0x41000000>;
            hash@1 { algo = "crc32"; }; hash@2 { algo = "sha1"; };
        };
        fdt@1 {
            data = /incbin/("board.dtb"); type = "flat_dt"; arch = "arm64"; compression = "none";
            hash@1 { algo = "crc32"; }; hash@2 { algo = "sha1"; };
        };
    };
    configurations {
        default = "config@1";
        config@1 { description = "CKB01"; kernel = "kernel@1"; fdt = "fdt@1"; };
    };
};
''')
        if upstream:
            its = self.work / "image.its"
            its.write_text(its.read_text().replace("config@1", "config@hk09"))
        self.source = self.work / "source.itb"
        subprocess.run(["mkimage", "-f", str(self.work / "image.its"), str(self.source)],
                       cwd=self.work, check=True, capture_output=True)

    def package(self, wireless=False, modem=False, acceleration=False, upstream=False):
        return subprocess.run([sys.executable, str(PACKAGER), str(self.source),
                               "--initramfs", str(self.initramfs), "--output", str(self.work / "out"),
                               *(["--upstream"] if upstream else []),
                               *(["--wireless"] if wireless else []),
                               *(["--modem"] if modem else []),
                               *(["--acceleration"] if acceleration else [])],
                              text=True, capture_output=True)

    def test_upstream_hk09_unchanged(self):
        self.make_fit(upstream=True, wireless=True, compressed_initramfs=True)
        result = self.package(upstream=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.source.read_bytes(), (self.work / "out/uimage-initramfs.itb").read_bytes())

    def test_upstream_checks_mhi(self):
        self.make_fit(upstream=True, wireless=True, missing_module=True)
        result = self.package(upstream=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("mhi_wwan_ctrl", result.stderr)

    def test_upstream_rejects_wildcard_heartbeat_firewall(self):
        self.make_fit(upstream=True, wireless=True, wildcard_hb_fw=True)
        result = self.package(upstream=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("sdx55 zone", result.stderr)

    def test_upstream_rejects_missing_usb_vbus_chain(self):
        self.make_fit(upstream=True, wireless=True, missing_usb_vbus=True)
        result = self.package(upstream=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("regulator-usb-5v-dcdc", result.stderr)

    def test_compact_bootstrap_contract_and_identity(self):
        spec = importlib.util.spec_from_file_location("fit_validation", PACKAGER)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        marker = {"format": "ckb01-squashfs-v1", "build_id": "a"*64}
        entries = {name: b"fixture" for name in REQUIRED}
        entries.update({"usr/share/ckb01-system/build-id": ("a"*64).encode(),
                        "usr/share/ckb01-system/bootstrap.json": json.dumps(marker).encode(),
                        "lib/functions/ckb01-system.sh": b"mount helper",
                        "lib/functions/ckb01-block.sh": b"block helper"})
        for name in ("cls_bpf", "act_bpf", "veth"):
            entries[f"lib/modules/6.18/{name}.ko"] = b"module"
        archive = cpio(list(entries), entries)
        path = self.work / "bootstrap.cpio"; path.write_bytes(archive)
        module.verify_initramfs(path, archive, daede=True)
        entries["usr/share/ckb01-system/build-id"] = b"wrong"
        archive = cpio(list(entries), entries); path.write_bytes(archive)
        with self.assertRaisesRegex(ValueError, "build ID mismatch"):
            module.verify_initramfs(path, archive, daede=True)

    def test_initramfs_rejects_unrelocatable_split_btf_module(self):
        spec = importlib.util.spec_from_file_location("fit_validation", PACKAGER)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)

        def make_elf64_ko(section_names):
            shstr = b"\x00"
            offsets = []
            for s in section_names:
                offsets.append(len(shstr))
                shstr += s.encode("ascii") + b"\x00"
            shnum = len(section_names) + 2  # NULL + sections + .shstrtab
            shstr_name_off = len(shstr)
            shstr += b".shstrtab\x00"
            shoff = 64
            shstr_off = shoff + shnum * 64
            ehdr = bytearray(64)
            ehdr[:6] = b"\x7fELF\x02\x01"
            struct.pack_into("<Q", ehdr, 40, shoff)
            struct.pack_into("<HHH", ehdr, 58, 64, shnum, shnum - 1)
            shdrs = bytearray(shnum * 64)
            for idx, name_off in enumerate(offsets, start=1):
                struct.pack_into("<I", shdrs, idx * 64, name_off)
            struct.pack_into("<I", shdrs, (shnum - 1) * 64, shstr_name_off)
            struct.pack_into("<QQ", shdrs, (shnum - 1) * 64 + 24, shstr_off, len(shstr))
            return bytes(ehdr + shdrs + shstr)

        base_entries = {name: b"fixture" for name in REQUIRED}
        for label, secs, should_fail in (
            ("no_btf", [".text"], False),
            ("relocatable_btf", [".text", ".BTF", ".BTF.base"], False),
            ("split_btf_no_base", [".text", ".BTF"], True),
        ):
            entries = dict(base_entries)
            entries["lib/modules/6.18/mhi_pci_generic.ko"] = make_elf64_ko(secs)
            archive = cpio(list(entries), entries)
            path = self.work / f"{label}.cpio"
            path.write_bytes(archive)
            if should_fail:
                with self.assertRaisesRegex(ValueError, r"split \.BTF without \.BTF\.base"):
                    module.verify_initramfs(path, archive)
            else:
                module.verify_initramfs(path, archive)

    def test_native_console_missing_is_reported_by_modem_validation(self):
        self.make_fit(modem=True, missing_console=True)
        result=self.package(modem=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('ckb01-modemd',result.stderr)

    def test_accelerated_fit_checks_contents_and_reserved_memory(self):
        self.make_fit(wireless=True, acceleration=True)
        r=self.package(wireless=True,acceleration=True)
        self.assertEqual(r.returncode,0,r.stderr)
        report=(self.work/'out/fit-report.json').read_text()
        self.assertIn('"core": 0',report)
        self.assertIn('"stock_fat_35m_fits": true',report)

    def test_acceleration_rejects_missing_module(self):
        self.make_fit(wireless=True,acceleration=True,missing_nss=True)
        r=self.package(wireless=True,acceleration=True)
        self.assertNotEqual(r.returncode,0)
        self.assertIn('nss_wifi_drv',r.stderr)

    def test_acceleration_rejects_missing_nss_reservation(self):
        self.make_fit(wireless=True,acceleration=True,bad_nss_memory=True)
        r=self.package(wireless=True,acceleration=True)
        self.assertNotEqual(r.returncode,0)
        self.assertIn('NSS',r.stderr)

    def test_modem_package_requires_actual_diag_reader(self):
        self.make_fit(modem=True, missing_diag=True)
        r=self.package(modem=True)
        self.assertNotEqual(r.returncode,0)
        self.assertIn("usr/libexec/ckb01-diag-reader",r.stderr)

    def test_rejects_internal_dwc_msi_for_ckb01(self):
        self.make_fit(dwc_msi=True)
        result = self.package()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GICv2m", result.stderr)

    def test_status_led_cannot_reuse_the_mobile_green_gpio(self):
        self.make_fit(wrong_status_led=True)
        result = self.package()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GPIO16", result.stderr)

    def test_valid_image_has_identical_usb_alias_and_boot_configurations(self):
        self.make_fit()
        result = self.package()
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.work / "out"
        image = output / "openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb"
        self.assertEqual(image.read_bytes(), (output / "uimage-initramfs.itb").read_bytes())
        self.assertIn(hashlib.sha256(image.read_bytes()).hexdigest(), (output / "sha256sums").read_text())
        alias = subprocess.check_output(["fdtget", "-t", "s", str(image),
                                         "/configurations/config@hk09", "kernel"], text=True).strip()
        self.assertEqual(alias, "kernel@1")

    def test_other_board_cannot_be_relabelled_as_ckb01(self):
        self.make_fit(board="prpl,haze")
        result = self.package()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("compatible", result.stderr)

    def test_missing_mhi_module_is_not_published(self):
        self.make_fit(missing_module=True)
        result = self.package()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("mhi_wwan_ctrl", result.stderr)
        self.assertFalse((self.work / "out" / "uimage-initramfs.itb").exists())

    def test_corrupted_payload_fails_hash_verification(self):
        self.make_fit()
        contents = self.source.read_bytes()
        position = contents.index(self.payload)
        damaged = bytearray(contents)
        damaged[position + 10] ^= 1
        self.source.write_bytes(damaged)
        result = self.package()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("hash", result.stderr.lower())

    def test_kernel_cannot_overlap_the_uboot_fit_buffer(self):
        self.make_fit(oversized=True)
        result = self.package()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("0x44000000", result.stderr)

    def test_swapped_or_duplicate_phy_binding_is_rejected(self):
        self.make_fit(swapped_phy=True)
        result = self.package()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PHY", result.stderr)

    def test_wireless_image_has_matching_board_data_and_runtime(self):
        self.make_fit(wireless=True)
        result = self.package(wireless=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wireless_checks_reject_a_wired_image(self):
        self.make_fit()
        result = self.package(wireless=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("wireless", result.stderr.lower())

    def test_other_board_data_is_never_published(self):
        self.make_fit(wireless=True, bad_bdf=True)
        result = self.package(wireless=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("BDF", result.stderr)

    def test_missing_firmware_segment_is_never_published(self):
        self.make_fit(wireless=True, missing_segment=True)
        result = self.package(wireless=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("q6_fw.b08", result.stderr)

    def workflow_package(self, *, misplaced=False):
        """Execute the actual CI step with the Linux 6.18 Kbuild output name."""
        self.make_fit(wireless=True, compressed_initramfs=True, modem=True, acceleration=True, daede=True)
        workspace = self.work / "workspace"
        workspace.mkdir()
        repo = PACKAGER.parents[1]
        (workspace / "builder").symlink_to(repo, target_is_directory=True)
        target = workspace / "openwrt/bin/targets/qualcommax/ipq807x"
        target.mkdir(parents=True)
        (target / "openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb").write_bytes(self.source.read_bytes())
        usr = workspace / "openwrt/build_dir/target-aarch64_cortex-a53_musl/linux-qualcommax_ipq807x/linux-6.18.55/usr"
        usr.mkdir(parents=True)
        (usr / "initramfs_inc_data").write_bytes(b"unrelated bytes" if misplaced else self.initramfs.read_bytes())
        # Linux also keeps an uncompressed input; it is not what .incbin embeds.
        (usr / "initramfs_data.cpio").write_bytes(b"not the compressed incbin input")
        (workspace / "logs").mkdir()
        (workspace / "artifacts").mkdir()
        for name in ("source-versions.txt", "config.buildinfo"):
            (workspace / "logs" / name).write_text("workflow fixture\n")
        workflow = (repo / ".github/workflows/build-ckb01.yml").read_text()
        section = workflow.split("      - name: Validate and package USB initramfs\n", 1)[1]
        section = section.split("\n      - name:", 1)[0]
        script = section.split("        run: |\n", 1)[1]
        script = "\n".join(line[10:] for line in script.splitlines())
        result = subprocess.run(["bash", "-c", script], cwd=workspace, text=True, capture_output=True,
                                env={**os.environ, "GITHUB_SHA": "test-builder-sha", "UPSTREAM_SHA": "test-source-sha",
                                     "GITHUB_STEP_SUMMARY": str(workspace / "summary.md")})
        return result, workspace

    def test_actual_workflow_accepts_linux_618_incbin_output(self):
        result, workspace = self.workflow_package()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((workspace / "artifacts/uimage-initramfs.itb").is_file())

    def test_actual_modem_workflow_validates_libexec_proxy_location(self):
        result, workspace = self.workflow_package()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((workspace / "artifacts/fit-report.json").exists(), result.stdout)
        self.assertFalse((workspace / "artifacts/UNVALIDATED-FIT.txt").exists())

    def test_modem_image_reports_stale_bootstrap(self):
        self.make_fit(modem=True, stale_bootstrap=True)
        result = self.package(modem=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('ckb01-modem-wait',result.stderr)

    def test_actual_workflow_preserves_fit_when_embedded_archive_validation_fails(self):
        result, workspace = self.workflow_package(misplaced=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (workspace / "artifacts/uimage-initramfs.itb").read_bytes(),
            self.source.read_bytes(),
        )
        self.assertIn("not embedded", (workspace / "logs/fit-validation.log").read_text())
        self.assertTrue((workspace / "artifacts/UNVALIDATED-FIT.txt").is_file())


if __name__ == "__main__":
    unittest.main()
