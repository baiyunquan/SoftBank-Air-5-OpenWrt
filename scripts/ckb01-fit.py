#!/usr/bin/env python3
"""Validate a CKB01 initramfs FIT and prepare the stock USB boot filename."""

import argparse
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib


IMAGE_NAME = "openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb"
BASE_FILES = ("sbin/init", "sbin/netifd", "usr/sbin/dropbear", "www/cgi-bin/luci")
UPSTREAM_FILES = BASE_FILES + (
    "usr/sbin/ckb01-heartbeat", "etc/init.d/ckb01-heartbeat", "etc/rc.d/S14ckb01-heartbeat",
    "etc/uci-defaults/98-ckb01-heartbeat", "etc/hotplug.d/firmware/11-ath11k-caldata",
    "usr/bin/qmicli", "usr/libexec/qmi-proxy",
)
REQUIRED_FILES = BASE_FILES + (
    "usr/sbin/ckb01-diag", "usr/sbin/ckb01-art-backup",
    "etc/uci-defaults/99-ckb01-network",
    "usr/sbin/ckb01-leds", "lib/functions/ckb01-leds.sh",
    "etc/init.d/ckb01-leds", "etc/rc.d/S98ckb01-leds",
)
REQUIRED_MODULES = ("mhi_pci_generic", "mhi_wwan_ctrl")
WIRELESS_FILES = (
    "lib/functions/ckb01-wifi.sh", "etc/hotplug.d/firmware/10-ckb01-caldata",
    "etc/init.d/ckb01-caldata", "etc/rc.d/S09ckb01-caldata",
    "etc/init.d/ckb01-wifi", "etc/rc.d/S95ckb01-wifi", "usr/sbin/ckb01-wifi-setup",
)
RADIO_FILES = (
    "usr/sbin/iw", "usr/bin/iwinfo", "usr/sbin/hostapd",
    "lib/firmware/IPQ8074/q6_fw.mdt", "lib/firmware/IPQ8074/m3_fw.mdt",
    "lib/firmware/regulatory.db",
)
RADIO_FILES += tuple(f"lib/firmware/IPQ8074/q6_fw.b{index:02d}" for index in (0, 1, 2, 3, 4, 5, 7, 8))
RADIO_FILES += tuple(f"lib/firmware/IPQ8074/m3_fw.b{index:02d}" for index in (0, 1, 2))
BDF_PATH = "lib/firmware/ath11k/IPQ8074/hw2.0/board-2.bin"
BDF_SHA256 = "d53ce59c18ccc20b83f485aa7328ab1b07e837f724642da7a2bd31c574c8de16"
OEM_PACKAGE = Path(__file__).resolve().parents[1] / "packages/ckb01-oem-tools"
OEM_FILES = (
    "usr/bin/oatprsync", "usr/bin/adb", "usr/libexec/timeout-coreutils",
    "usr/sbin/ckb01-oem", "usr/sbin/ckb01-adb", "lib/functions/ckb01-oem.sh",
    "usr/lib/ckb01-oem/adb-control.sh", "usr/share/ckb01-oem/adb-tcp-property.so",
    "usr/share/ckb01-oem/adb-payload.json", "usr/share/ckb01-oem/runtime-provenance.json",
    "usr/sbin/ckb01-diag-efs", "usr/libexec/ckb01-diag-reader",
    "usr/lib/ckb01-oem/diag-route-control.sh", "etc/init.d/ckb01-diag-route",
    "etc/rc.d/S97ckb01-diag-route", "etc/rc.d/K10ckb01-diag-route",
)


def command(*args):
    result = subprocess.run([str(arg) for arg in args], capture_output=True, check=False)
    if result.returncode:
        raise ValueError(f"{args[0]} failed: {result.stderr.decode(errors='replace').strip()[:400]}")
    return result.stdout


def prop(blob, node, name, kind="s"):
    value = command("fdtget", "-t", kind, blob, node, name).decode().strip()
    if kind == "x":
        return [int(word, 16) for word in value.split()]
    if kind == "bx":
        return bytes(int(word, 16) for word in value.split())
    return value


def children(blob, node):
    return command("fdtget", "-l", blob, node).decode().split()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def archive_entries(data):
    entries = {}
    offset = 0
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        require(header[:6] in (b"070701", b"070702"), "invalid initramfs newc archive")
        fields = [int(header[6 + index * 8:14 + index * 8], 16) for index in range(13)]
        size, name_size = fields[6], fields[11]
        start = offset + 110
        require(name_size > 0 and start + name_size <= len(data), "truncated initramfs name")
        name = data[start:start + name_size - 1].decode()
        offset = (start + name_size + 3) & ~3
        require(offset + size <= len(data), "truncated initramfs data")
        if name == "TRAILER!!!":
            return entries
        entries[name.removeprefix("./").lstrip("/")] = data[offset:offset + size]
        offset = (offset + size + 3) & ~3
    raise ValueError("initramfs archive has no TRAILER!!!")


def verify_oem_runtime(entries):
    for name in OEM_FILES:
        require(bool(entries.get(name)), f"OEM management initramfs is missing {name}")
    for installed, source in (("usr/sbin/ckb01-diag-efs", "ckb01-diag-efs"),
                              ("usr/lib/ckb01-oem/diag-route-control.sh", "diag-route-control.sh"),
                              ("etc/init.d/ckb01-diag-route", "ckb01-diag-route-init")):
        require(entries[installed] == (OEM_PACKAGE / "files" / source).read_bytes(),
                f"OEM DIAG initramfs has stale or changed {installed}")
    record = json.loads((OEM_PACKAGE / "vendor/provenance.json").read_text())
    for name, metadata in record["files"].items():
        installed = "usr/lib/ckb01-oem/runtime/" + name
        require(hashlib.sha256(entries.get(installed, b"")).hexdigest() == metadata["sha256"],
                f"OEM management runtime differs from provenance: {installed}")
    payload = json.loads((OEM_PACKAGE / "payload/provenance.json").read_text())
    require(hashlib.sha256(entries["usr/share/ckb01-oem/adb-tcp-property.so"]).hexdigest() == payload["sha256"],
            "SDX55 ARMv7 ADB payload differs from provenance")


def verify_initramfs(path, kernel, wireless=False, modem=False, acceleration=False, daede=False, upstream=False):
    compressed = path.read_bytes()
    require(bool(compressed) and compressed in kernel,
            "the supplied initramfs bytes are not embedded in the FIT kernel")
    if compressed.startswith(b"\x28\xb5\x2f\xfd"):
        data = command("zstd", "-q", "-d", "-c", path)
    elif compressed.startswith(b"\x1f\x8b"):
        data = gzip.decompress(compressed)
    else:
        data = compressed
    entries = archive_entries(data)
    paths = set(entries)
    for name in (UPSTREAM_FILES if upstream else REQUIRED_FILES):
        require(name in paths, f"initramfs is missing {name}")
    modules = REQUIRED_MODULES
    if upstream:
        modules += ("mhi_net", "qrtr_mhi", "rmnet")
        caldata = entries["etc/hotplug.d/firmware/11-ath11k-caldata"]
        require(b"oppo,ckb01)" in caldata, "CKB01 caldata hotplug case missing")
        require(b'caldata_extract "0:art"' in caldata and
                b"ath11k_patch_mac" in caldata and b"ath11k_set_macflag" in caldata,
                "CKB01 caldata hotplug must extract 0:art and patch Wi-Fi MACs")
        hb_defaults = entries["etc/uci-defaults/98-ckb01-heartbeat"]
        require(b"[ -f /etc/config/firewall ]" in hb_defaults and
                b"firewall.sdx55=zone" in hb_defaults and
                b"firewall.ckb01_heartbeat.src='sdx55'" in hb_defaults and
                b"firewall.ckb01_heartbeat.src='*'" not in hb_defaults,
                "CKB01 heartbeat firewall rule must be guarded and scoped to dedicated sdx55 zone")
        require(not any(name in entries for name in (
            "usr/sbin/ckb01-modemd", "usr/sbin/ckb01-oem", "usr/bin/dae",
            "etc/init.d/nss-wifi", "etc/uci-defaults/99-ckb01-network")),
            "unexpected downstream overlay in upstream build")
    if wireless:
        for name in (RADIO_FILES if upstream else WIRELESS_FILES + RADIO_FILES):
            require(bool(entries.get(name)), f"wireless initramfs is missing or has empty {name}")
        require(hashlib.sha256(entries.get(BDF_PATH, b"")).hexdigest() == BDF_SHA256,
                "wireless initramfs BDF does not match the CKB01 OEM board data")
        require(not any("/cal-ahb-" in name or name.endswith("/caldata.bin") for name in paths),
                "wireless initramfs must obtain unit calibration from ART at runtime")
        modules += ("ath11k", "ath11k_ahb", "mac80211", "cfg80211")
    if modem:
        verify_oem_runtime(entries)
        for name in ("usr/sbin/ckb01-modem", "usr/bin/qmicli", "usr/libexec/qmi-proxy",
                     "lib/netifd/proto/ckb01_qmi.sh", "lib/netifd/ckb01-update",
                     "usr/sbin/ckb01-session", "usr/sbin/ckb01-modem-wait", "usr/sbin/ckb01-mhi-debug",
                     "etc/init.d/ckb01-modem", "etc/rc.d/S96ckb01-modem",
                     "etc/init.d/ckb01-heartbeat", "etc/rc.d/S14ckb01-heartbeat",
                     "usr/sbin/uhttpd", "usr/share/ckb01-modem/heartbeat/index.html",
                     "etc/uci-defaults/98-ckb01-heartbeat",
                     "usr/share/ckb01-modem/mbn-sha256.json",
                     "usr/share/ckb01-modem/endpoint-evidence.json",
                     "usr/sbin/ckb01-modemd", "etc/init.d/ckb01-console", "etc/rc.d/S99ckb01-console",
                     "etc/config/ckb01-console", "usr/sbin/ckb01-sms-backup", "lib/upgrade/keep.d/ckb01-console",
                     "usr/share/rpcd/acl.d/luci-app-ckb01-modem.json",
                     "www/luci-static/resources/ckb01/api.js", "www/luci-static/resources/ckb01/widgets.js",
                     "www/luci-static/resources/ckb01/console.css",
                     "www/luci-static/resources/view/ckb01/overview.js",
                     "www/luci-static/resources/view/ckb01/signal.js",
                     "www/luci-static/resources/view/ckb01/sms.js",
                     "usr/share/luci/menu.d/luci-app-ckb01-modem.json",
                     "www/luci-static/resources/view/ckb01/cell.js",
                     "www/luci-static/resources/view/ckb01/radio.js",
                     "www/luci-static/resources/protocol/ckb01_qmi.js",
                     "etc/init.d/ckb01-radio", "etc/rc.d/S98ckb01-radio"):
            require(bool(entries.get(name)), f"modem initramfs is missing {name}")
        modem_files = Path(__file__).resolve().parents[1] / "packages/ckb01-modem/files"
        for installed, source in (("usr/sbin/ckb01-modem-wait", "ckb01-modem-wait"),
                                  ("usr/sbin/ckb01-mhi-debug", "ckb01-mhi-debug"),
                                  ("lib/netifd/proto/ckb01_qmi.sh", "ckb01_qmi.sh"),
                                  ("usr/share/ckb01-modem/endpoint-evidence.json", "endpoint-evidence.json"),
                                  ("etc/init.d/ckb01-console", "ckb01-console-init"),
                                  ("etc/config/ckb01-console", "ckb01-console.config"),
                                  ("usr/sbin/ckb01-sms-backup", "ckb01-sms-backup"),
                                  ("lib/upgrade/keep.d/ckb01-console", "ckb01-console.keep")):
            require(entries[installed] == (modem_files / source).read_bytes(),
                    f"modem initramfs has stale or changed {installed}")
        for lib in ("libqmi-glib.so", "libqrtr-glib.so", "libjson-c.so", "libglib-2.0.so", "libgio-2.0.so", "libgobject-2.0.so", "libsqlite3.so", "libubus.so", "libubox.so", "libblobmsg_json.so"):
            require(any(Path(name).name.startswith(lib) for name in paths),
                    f"modem initramfs is missing {lib}")
        require("usr/libexec/rpcd/ckb01.cell" not in paths,
                "legacy rpcd cell worker collides with native ckb01.cell object")
        require("usr/sbin/ModemManager" not in paths, "normal Air 5 image unexpectedly contains ModemManager")
        modules += ("mhi_net", "qrtr_mhi", "qrtr", "rmnet")
    if acceleration:
        for name in ('etc/init.d/nss-wifi', 'etc/rc.d/S19nss-wifi',
                     'usr/share/nss-wifi/flowtable.sh', 'etc/uci-defaults/90-nss-wifi-flowtable',
                     'etc/init.d/zram', 'etc/rc.d/S15zram',
                     'lib/firmware/qca-nss0-retail.bin', 'lib/firmware/qca-nss0-retail-12.5.bin'):
            require(bool(entries.get(name)), f"acceleration initramfs is missing {name}")
        overlay = Path(__file__).resolve().parents[1] / 'devices/oppo_ckb01/files'
        for name in ('etc/config/nss-wifi', 'etc/hotplug.d/iface/95-ckb01-nss-flowtable',
                     'etc/hotplug.d/net/30-ckb01-mhi-irq'):
            require(entries.get(name) == (overlay / name).read_bytes(),
                    f"acceleration initramfs has stale or missing {name}")
        require('etc/modules.d/55-ath11k' not in paths and
                'etc/modules.d/ath11k-ahb' not in paths,
                'ath11k must be probed by S19nss-wifi, not early autoload')
        modules += ('nss_wifi_drv', 'tun', 'nft_tproxy', 'nft_socket', 'zram')
    if daede:
        spec = importlib.util.spec_from_file_location("ckb01_daede", Path(__file__).with_name("ckb01-daede.py"))
        integration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(integration)
        if "usr/share/ckb01-system/bootstrap.json" in entries:
            marker = json.loads(entries["usr/share/ckb01-system/bootstrap.json"])
            require(marker.get("format") == "ckb01-squashfs-v1", "unknown bootstrap format")
            require(entries.get("usr/share/ckb01-system/build-id", b"").strip().decode() == marker["build_id"], "bootstrap build ID mismatch")
            for name in ("lib/functions/ckb01-system.sh", "lib/functions/ckb01-block.sh"):
                require(bool(entries.get(name)), f"bootstrap missing {name}")
            require("usr/bin/dae" not in entries and "usr/share/v2ray/geoip.dat" not in entries,
                    "bootstrap must leave proxy payloads in persistent SquashFS")
        else:
            integration.verify_entries(entries)
        modules += ("cls_bpf", "act_bpf", "veth")
    for module in modules:
        require(any(Path(name).name.replace("-", "_") in (f"{module}.ko", f"{module}.ko.zst", f"{module}.ko.gz")
                    for name in paths), f"initramfs is missing {module}")
    for name, data in entries.items():
        if Path(name).suffix == ".ko":
            sections = elf64_section_names(data)
            if sections is not None and ".BTF" in sections and ".BTF.base" not in sections:
                require(False, f"initramfs module {name} has un-relocatable split .BTF without .BTF.base")
    return paths


def elf64_section_names(raw):
    if len(raw) < 64 or raw[:4] != b"\x7fELF" or raw[4] != 2 or raw[5] != 1:
        return None
    shoff = struct.unpack_from("<Q", raw, 40)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", raw, 58)
    if not shentsize or not shnum or shstrndx >= shnum or shoff + shnum * shentsize > len(raw):
        return None
    shstr_off, shstr_size = struct.unpack_from("<QQ", raw, shoff + shstrndx * shentsize + 24)
    if shstr_off + shstr_size > len(raw):
        return None
    shstr = raw[shstr_off:shstr_off + shstr_size]
    names = set()
    for index in range(shnum):
        name_off = struct.unpack_from("<I", raw, shoff + index * shentsize)[0]
        if name_off < len(shstr):
            end = shstr.find(b"\x00", name_off)
            if end != -1:
                names.add(shstr[name_off:end].decode("ascii", "ignore"))
    return names


def verify_board(dtb, wireless=False, acceleration=False, upstream=False):
    require("oppo,ckb01" in prop(dtb, "/", "compatible").split(),
            "embedded DT compatible is not oppo,ckb01")
    if not upstream:
        require(prop(dtb, "/", "qcom,board-id", "x") == [8, 0], "unexpected CKB01 board ID")
    require(prop(dtb, "/memory@40000000", "reg", "x") == [0, 0x40000000, 0, 0x20000000],
            "CKB01 DT does not describe 512 MiB RAM")
    # OEM logical LEDs 0x100..0x603, cross-checked against both factory DTs.
    for name, label, gpio in (("wifi-green", "green:wlan", 3),
                              ("sim-red", "red:sim", 11), ("sim-green", "green:sim", 14),
                              ("status-green", "green:status", 16),
                              ("mobile-red", "red:mobile", 42), ("mobile-green", "green:mobile", 43),
                              ("mobile-blue", "blue:mobile", 18),
                              ("signal1-blue", "blue:signal1", 0),
                              ("signal2-blue", "blue:signal2", 19),
                              ("signal3-blue", "blue:signal3", 20), ("signal-red", "red:signal", 51)):
        node = f"/leds/led-{name}" if upstream else f"/leds/{name}"
        require(prop(dtb, node, "gpios", "x")[-2:] == [gpio, 0],
                f"LED {label} must use active-high GPIO{gpio}")
        if upstream:
            color, role = label.split(":")
            if role.startswith("signal"):
                if role[-1].isdigit():
                    require(prop(dtb, node, "function-enumerator", "x") == [int(role[-1])],
                            f"LED {name} has the wrong index")
                role = "indicator"
            require(prop(dtb, node, "function") == role and
                    prop(dtb, node, "color", "x") == [{"red": 1, "green": 2, "blue": 3}[color]],
                    f"LED {name} has the wrong function or color")
        else:
            require(prop(dtb, node, "label") == label, f"LED {name} has the wrong label")
    if upstream:
        require(prop(dtb, "/soc/mdio@90000", "reset-gpios", "x")[-2:] == [37, 1],
                "CKB01 PHY reset must be GPIO37 active low")
        require(prop(dtb, "/regulator-usb-5v-dcdc", "compatible") == "regulator-fixed" and
                prop(dtb, "/regulator-usb-5v-dcdc", "gpios", "x")[-2:] == [12, 0],
                "CKB01 rear USB 5V DC-DC must be GPIO12 active high")
        require(prop(dtb, "/regulator-usb-5v-vbus", "compatible") == "regulator-fixed" and
                prop(dtb, "/regulator-usb-5v-vbus", "gpios", "x")[-2:] == [4, 0] and
                prop(dtb, "/regulator-usb-5v-vbus", "vin-supply", "x") ==
                prop(dtb, "/regulator-usb-5v-dcdc", "phandle", "x"),
                "CKB01 rear USB 5V VBUS must be GPIO4 active high chained to 5V DC-DC")
        require(prop(dtb, "/soc/serial@78b1000", "status") == "okay" and
                prop(dtb, "/soc/pinctrl@1000000/blsp1-uart3-state", "pins").split() == ["gpio48", "gpio49"],
                "CKB01 blsp1_uart3 must be enabled with 2-wire GPIO48/49 pinctrl")
    frame = "/soc/interrupt-controller@b000000/v2m@0"
    try:
        require(prop(dtb, frame, "compatible") == "arm,gic-v2m-frame",
                "CKB01 MSI parent must be GICv2m")
        require(prop(dtb, "/soc/pcie@20000000", "msi-parent", "x") ==
                prop(dtb, frame, "phandle", "x"),
                "CKB01 PCIe must route MSI to GICv2m")
    except ValueError as error:
        raise ValueError("CKB01 PCIe is missing the verified GICv2m MSI route") from error
    for port, label, address in ((1, "wan", 8), (2, "lan", 9)):
        node = f"/soc/ppe@3a000000/ports/port@{port}"
        phy = f"/soc/mdio@90000/ethernet-phy-package@8/ethernet-phy@{address:x}"
        require(prop(dtb, node, "label") == label, f"port{port} has the wrong network role")
        require(prop(dtb, node, "phy-mode") == "psgmii", f"port{port} is not PSGMII")
        require(prop(dtb, phy, "reg", "x") == [address], f"port{port} PHY address is wrong")
        try:
            expected = prop(dtb, phy, "phandle", "x")
        except ValueError as error:
            raise ValueError(f"port{port} PHY is not referenced by the switch") from error
        require(prop(dtb, node, "phy-handle", "x") == expected,
                f"port{port} PHY binding is wrong")
    if wireless:
        node = "/soc/wifi@c0000000"
        require(prop(dtb, node, "status") == "okay", "wireless DT is disabled")
        variant = "qcom,calibration-variant" if upstream else "qcom,ath11k-calibration-variant"
        require(prop(dtb, node, variant) == "OPPO-CKB01",
                "wireless DT has the wrong BDF variant")
        require(prop(dtb, node, "qcom,ath11k-fw-memory-mode", "x") == [1],
                "wireless DT must use firmware memory mode 1")
        regions = [prop(dtb, f"/reserved-memory/{name}", "reg", "x")
                   for name in children(dtb, "/reserved-memory")]
        for address, size in ((0x4B000000, 0x3700000), (0x4E700000, 0x100000), (0x4E800000, 0x100000)):
            require([0, address, 0, size] in regions,
                    f"wireless DT has the wrong 512MB reserved-memory region at {address:#x}")


    if acceleration:
        regions = [prop(dtb, f"/reserved-memory/{name}", "reg", "x")
                   for name in children(dtb, "/reserved-memory")]
        require([0, 0x40000000, 0, 0x1000000] in regions,
                'NSS must retain the 16MiB reservation below the kernel')
        for node, core in (('/soc/nss@40000000', 0), ('/soc/nss@40800000', 1)):
            require(prop(dtb, node, 'compatible') == 'qcom,nss', 'missing NSS DT core')
            require(prop(dtb, node, 'qcom,id', 'x') == [core], 'wrong NSS core id')
            if core == 1:
                require(prop(dtb, node, 'status') == 'disabled', 'NSS core1 must remain disabled')
            else:
                try:
                    status = prop(dtb, node, 'status')
                except ValueError:
                    status = 'okay'
                require(status in ('okay', 'ok'), 'NSS core0 is disabled')
                require(prop(dtb, node, 'qcom,load-addr', 'x') == [0x40000000],
                        'NSS core0 load address must stay below the kernel')
        refs = prop(dtb, '/soc/nss-common', 'memory-region', 'x')
        matching = [f"/reserved-memory/{name}" for name in children(dtb, '/reserved-memory')
                    if prop(dtb, f"/reserved-memory/{name}", 'reg', 'x') == [0, 0x40000000, 0, 0x1000000]]
        require(len(matching) == 1 and prop(dtb, matching[0], 'phandle', 'x') == refs,
                'NSS common must reference the reserved 16MiB')


def boot_safety(fit, kernel):
    footprint = max(len(kernel), struct.unpack_from('<Q', kernel, 16)[0])
    return {
        'kernel_footprint_bytes': footprint,
        'fit_size_bytes': fit.stat().st_size,
        'kernel_buffer_safe': 0x41000000 + footprint < 0x44000000,
        'fit_buffer_safe': 0x44000000 + fit.stat().st_size < 0x4A400000,
        # Reserve 1MiB for the FAT metadata and directory in the stock 35MiB image.
        'stock_fat_35m_fits': fit.stat().st_size <= 34 * 1024 * 1024,
    }


def verify_fit(fit, initramfs, work, wireless=False, modem=False, acceleration=False, daede=False, upstream=False):
    default = "config@hk09" if upstream else "config@1"
    require(prop(fit, "/configurations", "default") == default, f"FIT default must be {default}")
    config = "/configurations/" + default
    kernel_node = prop(fit, config, "kernel")
    fdt_node = prop(fit, config, "fdt")
    require(kernel_node == "kernel@1" and fdt_node == "fdt@1", "unexpected stock FIT image names")
    images = children(fit, "/images")
    require(set(images) == {kernel_node, fdt_node}, "expected one kernel and one DTB in the FIT")
    payloads = {}
    for node in images:
        output = work / f"{node}.bin"
        command("dumpimage", "-T", "flat_dt", "-p", images.index(node), "-o", output, fit)
        payload = output.read_bytes()
        hashes = {}
        for child in children(fit, f"/images/{node}"):
            if child.startswith("hash"):
                child_path = f"/images/{node}/{child}"
                algorithm = prop(fit, child_path, "algo")
                expected = prop(fit, child_path, "value", "bx")
                if algorithm == "crc32":
                    actual = struct.pack(">I", zlib.crc32(payload))
                elif algorithm in ("sha1", "sha256"):
                    actual = hashlib.new(algorithm, payload).digest()
                else:
                    raise ValueError(f"unsupported FIT hash {algorithm}")
                require(actual == expected, f"FIT hash mismatch in {node}/{child}")
                hashes[algorithm] = actual.hex()
        require("crc32" in hashes and "sha1" in hashes, f"{node} needs stock-compatible CRC32/SHA1 hashes")
        payloads[node] = payload
    kernel_path = f"/images/{kernel_node}"
    require(prop(fit, kernel_path, "arch") == "arm64", "kernel is not AArch64")
    require(prop(fit, kernel_path, "os") == "linux", "kernel OS is not Linux")
    require(prop(fit, kernel_path, "type") == "kernel", "FIT payload is not a kernel")
    require(prop(fit, kernel_path, "compression") == "gzip", "kernel must be gzip compressed")
    for name in ("load", "entry"):
        require(prop(fit, kernel_path, name, "x") == [0x41000000], f"unexpected kernel {name} address")
    kernel = gzip.decompress(payloads[kernel_node])
    require(kernel[56:60] == b"ARM\x64", "decompressed kernel is not an ARM64 Image")
    footprint = max(len(kernel), struct.unpack_from("<Q", kernel, 16)[0])
    require(0x41000000 + footprint < 0x44000000,
            "kernel footprint reaches the U-Boot FIT buffer at 0x44000000")
    require(0x44000000 + fit.stat().st_size < 0x4A400000,
            "FIT buffer reaches the stock reserved-memory area at 0x4a400000")
    dtb = work / "ckb01.dtb"
    dtb.write_bytes(payloads[fdt_node])
    verify_board(dtb, wireless, acceleration, upstream)
    paths = verify_initramfs(initramfs, kernel, wireless, modem, acceleration, daede, upstream)
    return dtb, paths, {
        **boot_safety(fit, kernel),
        "fit_default": default, "upstream": upstream, "sdx55_heartbeat": upstream or modem,
        "acceleration": {"enabled": acceleration, "core": 0 if acceleration else None,
                         "cellular_validation": "pending", "wifi_validation": "pending"},
        "board": "oppo,ckb01", "hardware_validation": "not performed",
        "rootfs_mode": "compact-bootstrap" if "usr/share/ckb01-system/bootstrap.json" in paths else "full-initramfs",
        "persistent_system_required_for_dae": "usr/share/ckb01-system/bootstrap.json" in paths,
        "kernel_load": "0x41000000", "kernel_entry": "0x41000000",
        "kernel_footprint_bytes": footprint, "fit_size_bytes": fit.stat().st_size,
        "initramfs_sha256": hashlib.sha256(initramfs.read_bytes()).hexdigest(),
        "initramfs_input": str(initramfs),
        "wireless": {"enabled": wireless, "bdf_sha256": BDF_SHA256 if wireless else None,
                     "calibration_source": "unit ART at boot" if wireless else None,
                     "hardware_validation": "not performed"},
        "modem": {"enabled": modem, "control_validation": "pending", "data_validation": "pending", "n78_validation": "pending"},
        "port_mapping": {"LAN1": "wan / switch port1 / PHY8 (hardware verified)",
                         "LAN2": "lan / switch port2 / PHY9 (hardware verified)"},
    }


def package(source, initramfs, output, wireless=False, modem=False, acceleration=False, daede=False, upstream=False):
    with tempfile.TemporaryDirectory(prefix="ckb01-package-") as temporary:
        work = Path(temporary)
        fit = work / IMAGE_NAME
        shutil.copyfile(source, fit)
        output.mkdir(parents=True, exist_ok=True)
        command('dumpimage', '-T', 'flat_dt', '-p', 0, '-o', work / 'safety-kernel.gz', fit)
        try:
            safety_kernel = gzip.decompress((work / 'safety-kernel.gz').read_bytes())
            safety = boot_safety(fit, safety_kernel)
        except (OSError, zlib.error, struct.error, EOFError) as error:
            safety = {'kernel_buffer_safe': False, 'error': str(error)}
        (output / 'boot-safety.json').write_text(json.dumps(safety, indent=2) + '\n')
        dtb, paths, report = verify_fit(fit, initramfs, work, wireless, modem, acceleration, daede, upstream)
        if not upstream:
            alias = "/configurations/config@hk09"
            if "config@hk09" not in children(fit, "/configurations"):
                command("fdtput", "-c", fit, alias)
            for name, value in (("description", "OpenWrt OPPO CKB01 HK09"),
                                ("kernel", "kernel@1"), ("fdt", "fdt@1")):
                command("fdtput", "-t", "s", fit, alias, name, value)
            # Tree growth must preserve payload bytes and their hashes.
            dtb, paths, report = verify_fit(fit, initramfs, work, wireless, modem, acceleration, daede, upstream)
        command("dumpimage", "-l", fit)
        (work / "fit-report.json").write_text(json.dumps(report, indent=2) + "\n")
        (work / "initramfs-files.txt").write_text("\n".join(sorted(paths)) + "\n")
        command("dtc", "-q", "-I", "dtb", "-O", "dts", "-o", work / "ckb01.dts", dtb)
        output.mkdir(parents=True, exist_ok=True)
        names = (IMAGE_NAME, "ckb01.dtb", "ckb01.dts", "fit-report.json", "initramfs-files.txt")
        for name in names:
            shutil.copyfile(work / name, output / name)
        shutil.copyfile(fit, output / "uimage-initramfs.itb")
        (output / "sha256sums").write_text("".join(
            f"{hashlib.sha256((output / name).read_bytes()).hexdigest()}  {name}\n"
            for name in (*names, "uimage-initramfs.itb")))
        print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fit", type=Path)
    parser.add_argument("--initramfs", type=Path, required=True,
                        help="kernel usr/initramfs_inc_data (must be embedded in the Image)")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wireless", action="store_true", help="require CKB01 ath11k DT, BDF and runtime contents")
    parser.add_argument("--modem", action="store_true", help="require native MHI QMI/QRTR tools and dependencies")
    parser.add_argument("--acceleration", action="store_true", help="require CKB01 NSS/PPE deployment contents")
    parser.add_argument("--daede", action="store_true", help="verify the actual preinstalled dae payload")
    parser.add_argument("--upstream", action="store_true",
                        help="check native HK09 FIT and stock OpenWrt userspace without rewriting the FIT")
    args = parser.parse_args()
    if args.upstream and (args.modem or args.acceleration or args.daede):
        parser.error("--upstream cannot use downstream overlay options")
    try:
        package(args.fit, args.initramfs, args.output, args.wireless or args.upstream, args.modem, args.acceleration, args.daede, args.upstream)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"CKB01 FIT validation failed: {error}\n")


if __name__ == "__main__":
    main()
