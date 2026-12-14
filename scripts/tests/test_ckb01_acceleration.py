"""Exercise NSS interface notifications and the immutable acceleration settings."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
OVERLAY = ROOT / 'devices/oppo_ckb01/files'
HOOK = OVERLAY / 'etc/hotplug.d/iface/95-ckb01-nss-flowtable'

class Acceleration(unittest.TestCase):
    def notify(self, action, interface='cellular', available=True):
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp); calls=work/'calls'
            for name in ('board_name','fw4','flowtable'):
                f=work/name
                f.write_text('#!/bin/sh\n' + ('echo oppo,ckb01\n' if name=='board_name' else 'echo "'+name+' $*" >> "$CALLS"\n'))
                f.chmod(0o755)
            env=dict(os.environ,PATH=tmp+':'+os.environ['PATH'],ACTION=action,
                     INTERFACE=interface,CALLS=str(calls))
            # Source the real hotplug script, substituting only host-specific dependencies.
            content=HOOK.read_text().replace('. /lib/functions/system.sh','')
            content=content.replace('/usr/share/nss-wifi/flowtable.sh',str(work/'flowtable'))
            if not available:(work/'flowtable').unlink()
            result=subprocess.run(['sh','-c',content],env=env,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            return calls.read_text().splitlines() if calls.exists() else []

    def test_rawip_up_and_update_reuse_upstream_helper(self):
        for action in ('ifup','ifupdate'):
            self.assertEqual(self.notify(action),['flowtable '])

    def test_down_flushes_stale_flowtable_via_firewall_reload(self):
        self.assertEqual(self.notify('ifdown'),['fw4 reload'])

    def test_unrelated_or_host_only_notifications_do_nothing(self):
        self.assertEqual(self.notify('ifup','lan'),[])
        self.assertEqual(self.notify('ifup',available=False),[])
        self.assertEqual(self.notify('iflink'),[])

    def test_nss_parameters_are_a_list_and_fit_512m_budget(self):
        text=(OVERLAY/'etc/config/nss-wifi').read_text()
        for param in ('pool_low=2048','pool_size=10240','payloads=4096','radio_bufs=4096'):
            self.assertIn("list param '"+param+"'",text)
        self.assertIn("option offload '1'",text)
        self.assertFalse((OVERLAY/'etc/modules.d/55-ath11k').exists())

    def test_mhi_irq_hotplug_pins_only_mhi_msi_irqs_to_cpu2_and_3(self):
        script=OVERLAY/'etc/hotplug.d/net/30-ckb01-mhi-irq'
        with tempfile.TemporaryDirectory() as tmp:
            proc=Path(tmp)/'proc'
            proc.mkdir()
            (proc/'interrupts').write_text(
                '           CPU0       CPU1       CPU2       CPU3\n'
                ' 52:          1          0          0          0 GICv2m-PCI-MSI-0000:01:00.0   0 Edge      bhi\n'
                ' 53:        746          0          0          0 GICv2m-PCI-MSI-0000:01:00.0   1 Edge      mhi\n'
                ' 57:     218292          0          0          0 GICv2m-PCI-MSI-0000:01:00.0   5 Edge      mhi, mhi\n'
                ' 58:     155813          0          0          0 GICv2m-PCI-MSI-0000:01:00.0   6 Edge      mhi, mhi\n'
                ' 87:    2181630          0          0          0 GIC-0 412 Edge      39000000.nss\n'
            )
            for irq in ('52','53','57','58','87'):
                d=proc/'irq'/irq
                d.mkdir(parents=True)
                (d/'smp_affinity_list').write_text('0-3\n')
            env=dict(os.environ,ACTION='add',INTERFACE='rmnet_data0',
                     CKB01_BOARD_NAME='oppo,ckb01',CKB01_PROC_ROOT=str(proc))
            res=subprocess.run(['sh',str(script)],env=env,text=True,capture_output=True)
            self.assertEqual(res.returncode,0,res.stderr)
            self.assertEqual((proc/'irq/53/smp_affinity_list').read_text().strip(),'2')
            self.assertEqual((proc/'irq/57/smp_affinity_list').read_text().strip(),'3')
            self.assertEqual((proc/'irq/58/smp_affinity_list').read_text().strip(),'2')
            self.assertEqual((proc/'irq/52/smp_affinity_list').read_text().strip(),'0-3')
            self.assertEqual((proc/'irq/87/smp_affinity_list').read_text().strip(),'0-3')
            # Unrelated interfaces or actions leave existing affinity untouched.
            (proc/'irq/53/smp_affinity_list').write_text('0\n')
            for bad_env in (
                dict(env,INTERFACE='wan'),
                dict(env,ACTION='remove'),
            ):
                r2=subprocess.run(['sh',str(script)],env=bad_env,text=True,capture_output=True)
                self.assertEqual(r2.returncode,0,r2.stderr)
                self.assertEqual((proc/'irq/53/smp_affinity_list').read_text().strip(),'0')

    def test_rmnet_redir_patch_and_session_and_network_tuning(self):
        patch_text=(ROOT/'patches/tree/ckb01/0011-nss-wifi-drv-rmnet-redir.patch').read_text()
        for needle in ('nss_redir_is_rmnet','"rmnet"','nss_redir_mac','perm_addr'):
            self.assertIn(needle,patch_text)
        self.assertIn('-	if (r->eth && !r->gro && (dev->wanted_features & NETIF_F_GRO)) {',patch_text)
        self.assertIn('+	if (!r->gro && (dev->wanted_features & NETIF_F_GRO)) {',patch_text)

        session_text=(ROOT/'packages/ckb01-modem/src/session.c').read_text()
        self.assertIn('"ethtool", "-K", CKB01_RMNET_IFNAME',session_text)
        self.assertIn('"rx", "on", "tx", "on"',session_text)

        net_text=(OVERLAY/'etc/uci-defaults/99-ckb01-network').read_text()
        self.assertIn('delete network.lan.macaddr',net_text)
        self.assertIn('uci set "network.$dev.macaddr=$lan_mac"',net_text)
        self.assertIn('masq6=0',net_text)
        self.assertIn("set dhcp.lan.ndp='relay'",net_text)
        self.assertIn("set dhcp.cellular.ndp='relay'",net_text)

    def test_rmnet_tx_csum_skip_patch_and_immortalwrt_zju_feed(self):
        patch_text=(ROOT/'patches/tree/ckb01/0012-qualcommax-rmnet-tx-csum-skip-stats.patch').read_text()
        for needle in (
            '954-ckb01-rmnet-tx-csum-skip-stats.patch',
            'drivers/net/ethernet/qualcomm/rmnet/rmnet_map_data.c',
            'NETIF_F_IP_CSUM | NETIF_F_IPV6_CSUM',
            'priv->stats.csum_skipped++;',
        ):
            self.assertIn(needle,patch_text)

        feeds_text=(OVERLAY/'etc/apk/repositories.d/customfeeds.list').read_text()
        self.assertIn(
            'https://mirrors.zju.edu.cn/immortalwrt/snapshots/packages/aarch64_cortex-a53/luci/packages.adb',
            feeds_text,
        )
        self.assertIn(
            'https://mirrors.zju.edu.cn/immortalwrt/snapshots/packages/aarch64_cortex-a53/packages/packages.adb',
            feeds_text,
        )
        key_text=(OVERLAY/'etc/apk/keys/immortalwrt-snapshots.pem').read_text().strip()
        self.assertTrue(key_text.startswith('-----BEGIN PUBLIC KEY-----'))
        self.assertTrue(key_text.endswith('-----END PUBLIC KEY-----'))

if __name__=='__main__':unittest.main()
