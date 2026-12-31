"""Compile and contract tests for the bidirectional OPPO CKB01 SysDaemon heartbeat."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / 'packages/ckb01-heartbeat'


class Ckb01HeartbeatTests(unittest.TestCase):
    def test_daemon_compiles_cleanly_with_strict_warnings(self):
        src = PKG / 'src/ckb01-heartbeat.c'
        self.assertTrue(src.is_file(), 'ckb01-heartbeat.c is missing')
        with tempfile.TemporaryDirectory(prefix='ckb01-hb-test-') as tmp:
            exe = Path(tmp) / 'ckb01-heartbeat'
            res = subprocess.run(
                ['cc', '-Wall', '-Wextra', '-Werror', '-O2', str(src), '-o', str(exe)],
                text=True, capture_output=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            # Invalid usage returns exit code 2 without opening sockets.
            usage = subprocess.run([str(exe)], text=True, capture_output=True)
            self.assertEqual(usage.returncode, 2)
            bad = subprocess.run([str(exe), 'unknown'], text=True, capture_output=True)
            self.assertEqual(bad.returncode, 2)

    def test_init_and_defaults_syntax_and_contracts(self):
        init_script = PKG / 'files/ckb01-heartbeat.init'
        defaults = PKG / 'files/ckb01-heartbeat.defaults'
        makefile = PKG / 'Makefile'
        for path in (init_script, defaults):
            self.assertTrue(path.is_file(), f'{path} is missing')
            subprocess.run(['sh', '-n', str(path)], check=True)

        init_text = init_script.read_text()
        self.assertIn('START=14', init_text)
        self.assertIn('for role in listen send; do', init_text)
        self.assertIn('/usr/sbin/ckb01-heartbeat', init_text)
        self.assertIn('169.254.10.1/32', init_text)

        def_text = defaults.read_text()
        self.assertIn("add_list network.loopback.ipaddr='169.254.10.1/32'", def_text)
        self.assertIn("set network.sdx55.device='mhi_swip0'", def_text)
        self.assertIn("set network.sdx55.ipaddr='169.254.10.1/24'", def_text)
        self.assertIn('if [ -f /etc/config/firewall ]; then', def_text)
        self.assertIn("set firewall.ckb01_heartbeat.dest_port='19888'", def_text)
        self.assertIn('uci commit firewall', def_text)

        mk_text = makefile.read_text()
        self.assertIn('PKG_FLAGS:=nonshared', mk_text)
        self.assertIn('S14ckb01-heartbeat', mk_text)
        self.assertIn('98-ckb01-heartbeat', mk_text)


if __name__ == '__main__':
    unittest.main()
