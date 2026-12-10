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

if __name__=='__main__':unittest.main()
