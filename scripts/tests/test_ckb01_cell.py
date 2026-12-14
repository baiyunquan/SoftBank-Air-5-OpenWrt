"""Actual wire captures and transport-mocked cell transactions; no hardware."""
import json, pathlib, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
SRC=ROOT/'packages/ckb01-modem/src'
FIX=ROOT/'scripts/tests/fixtures'
class CellControl(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory(); p=pathlib.Path(cls.tmp.name);cls.exe=p/'cell-test'
  flags=subprocess.check_output(['pkg-config','--cflags','--libs','qmi-glib','qrtr-glib','json-c'],text=True).split()
  subprocess.run(['cc','-std=c11','-D_GNU_SOURCE','-Wall','-Wextra','-Werror','-O1','-I'+str(SRC),'-DCKB01_LOCK_OBSERVE_US=5000000','-DCKB01_CELL_JOURNAL="'+str(p/'journal.json')+'"','-DCKB01_CELL_LOCK="'+str(p/'radio.lock')+'"',str(FIX/'ckb01_cell_harness.c'),*[str(x) for x in SRC.glob('*.c') if x.name!='main.c'],'-Wl,--wrap=request','-Wl,--wrap=execute',*flags,'-o',str(cls.exe)],check=True)
  cls.capture=json.loads((FIX/'ckb01_nr_scan.json').read_text())
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def run_cli(self,*args):return subprocess.run([str(self.exe),*map(str,args)],text=True,capture_output=True)
 def test_identity_matches_successful_live_wire(self):
  r=self.run_cli('encode',928,504990,30,41);self.assertEqual(r.returncode,0,r.stderr)
  self.assertEqual(r.stdout.strip(),'a003010000009eb4070000000000000100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000')
 def test_n78_mask_and_pci_zero(self):
  r=self.run_cli('encode',0,640000,30,78);self.assertEqual(r.returncode,0)
  b=bytes.fromhex(r.stdout);self.assertEqual(len(b),74);self.assertEqual(b[:2],b'\0\0');self.assertEqual(b[10:26],bytes.fromhex('00000000000000000020000000000000'))
 def test_same_pci_and_arfcn_with_wrong_nci_is_not_success(self):
  d=json.loads(self.run_cli('lock-wrong-nci').stdout);self.assertFalse(d['ok']);self.assertFalse(d['serving_matches']);self.assertEqual(d['test_sets'],1);self.assertEqual(d['test_clears'],1)
 def test_invalid_n41_scs_never_sends_set(self):
  d=json.loads(self.run_cli('lock-bad-scs').stdout);self.assertFalse(d['ok']);self.assertEqual(d['test_sets'],0)
 def test_lte_lock_uses_af_d7_and_actual_serving(self):
  d=json.loads(self.run_cli('lte-success').stdout);self.assertTrue(d['ok']);self.assertTrue(d['readback_matches']);self.assertTrue(d['serving_matches']);self.assertEqual(d['readback']['tlvs']['10'],'0187001405');self.assertEqual(d['test_sets'],1)
 def test_lte_clear_reads_back_empty_list(self):
  d=json.loads(self.run_cli('lte-clear').stdout);self.assertTrue(d['ok']);self.assertEqual(d['readback']['tlvs']['10'],'00');self.assertEqual(d['test_clears'],1)
 def test_lte_invalid_target_or_changed_connection_never_writes(self):
  for case in ['lte-wrong-rat','lte-bad-pci','lte-bad-freq']:
   d=json.loads(self.run_cli(case).stdout);self.assertFalse(d['ok']);self.assertEqual(d['test_sets'],0);self.assertEqual(d['test_clears'],0)
 def test_lte_set_error_restores_baseline_once(self):
  d=json.loads(self.run_cli('lte-set-fail').stdout);self.assertFalse(d['ok']);self.assertTrue(d['rollback']['ok']);self.assertEqual(d['test_sets'],1);self.assertEqual(d['test_clears'],1)
 def test_n78_transaction_has_no_n41_policy_fence(self):
  d=json.loads(self.run_cli('lock-n78').stdout);self.assertTrue(d['ok']);self.assertEqual(d['test_sets'],1);self.assertEqual(d['readback']['target']['bands'],[78])
 def test_invalid_identity_rejected(self):
  for values in [(1008,504990,30,41),(928,0,30,41),(928,504990,1,41),(928,504990,30,513)]:self.assertNotEqual(self.run_cli('encode',*values).returncode,0)
 def test_lte_real_measurement_has_serving_and_neighbours(self):
  raw='0164f000d4b8809c8d0f140587000318162a038700abffcdfcf2fd2e00880079ff65fc56fd2300860071ff3bfc56fd1f00'
  r=self.run_cli('lte',raw);self.assertEqual(r.returncode,0,r.stderr);d=json.loads(r.stdout)
  self.assertEqual(d['serving']['rat'],'lte');self.assertEqual(d['serving']['pci'],135);self.assertEqual(d['serving']['arfcn'],1300);self.assertEqual(d['serving']['eci'],'260938880');self.assertEqual(len(d['cells']),3)
  self.assertAlmostEqual(d['cells'][0]['rsrp'],-81.9)
 def test_lte_measurement_truncation_is_rejected(self):
  for raw in ['','00','0164f000d4b8809c8d0f140587000318162a038700']:
   self.assertNotEqual(self.run_cli('lte',raw).returncode,0)
 def test_real_scan_preserves_nci_and_unknown_scs(self):
  r=self.run_cli('scan',self.capture['tlv17']);self.assertEqual(r.returncode,0,r.stderr)
  d=json.loads(r.stdout);self.assertEqual(len(d['cells']),5);self.assertEqual(d['cells'][0]['ncis'],[self.capture['first_nci']]);self.assertIsNone(d['cells'][1]['rsrp']);self.assertTrue(all(x['scs_khz'] is None for x in d['cells']))
 def test_n78_scan_mask_and_band_decode(self):
  d=json.loads(self.run_cli('scan-n78').stdout);self.assertTrue(d['ok']);self.assertEqual(d['band_scope'],78)
  raw=bytearray.fromhex(self.capture['tlv17']);raw[9:11]=(269).to_bytes(2,'little')
  d=json.loads(self.run_cli('scan',raw.hex()).stdout);self.assertEqual(d['cells'][0]['band'],78)
 def test_scan_truncation_and_trailing_bytes_rejected(self):
  raw=self.capture['tlv17']
  for x in [raw[:-2],raw+'00',raw[:12],'']:
   self.assertNotEqual(self.run_cli('scan',x).returncode,0)
 def test_empty_clear_error_is_not_success(self):
  d=json.loads(self.run_cli('clear-empty').stdout);self.assertFalse(d['ok']);self.assertFalse(d['clear_accepted']);self.assertEqual(d['test_clears'],1)
 def test_recovery_restores_exact_identity_and_verifies_serving(self):
  d=json.loads(self.run_cli('recover-success').stdout);self.assertTrue(d['ok']);self.assertTrue(d['configuration_matches']);self.assertTrue(d['serving_matches']);self.assertEqual(d['test_sets'],1)
 def test_old_boot_recovery_never_replays_lock(self):
  d=json.loads(self.run_cli('recover-stale').stdout);self.assertFalse(d['ok']);self.assertEqual(d['test_sets'],0)
 def test_clear_ack_retains_query_error(self):
  d=json.loads(self.run_cli('clear-active').stdout);self.assertTrue(d['ok']);self.assertEqual(d['readback']['protocol_error'],3);self.assertEqual(d['lock_state'],'cleared_by_ack_empty_query')
 def test_failed_set_rolls_back_once_without_retry(self):
  d=json.loads(self.run_cli('set-fail').stdout);self.assertFalse(d['ok']);self.assertEqual(d['test_sets'],1);self.assertEqual(d['test_clears'],1);self.assertTrue(d['rollback']['ok'])
 def test_success_requires_readback_and_serving_identity(self):
  d=json.loads(self.run_cli('lock-success').stdout);self.assertTrue(d['ok']);self.assertTrue(d['readback_matches']);self.assertTrue(d['serving_matches']);self.assertEqual(d['serving']['tac'],4195454);self.assertEqual(d['test_sets'],1);self.assertEqual(d['test_clears'],0)
 def test_scan_temporarily_releases_active_lock_then_restores(self):
  d=json.loads(self.run_cli('scan-active').stdout);self.assertTrue(d['ok']);self.assertEqual(d['test_clears'],1);self.assertEqual(d['test_sets'],1);self.assertTrue(d['restore']['configuration_matches']);self.assertTrue(d['restore']['serving_matches']);self.assertEqual(d['scan_status'],0)
 def test_rejected_scan_still_restores_active_lock(self):
  d=json.loads(self.run_cli('scan-reject').stdout);self.assertFalse(d['ok']);self.assertEqual(d['test_clears'],1);self.assertEqual(d['test_sets'],1);self.assertTrue(d['restore']['configuration_matches'])
 def test_scan_restore_failure_is_not_success(self):
  d=json.loads(self.run_cli('scan-restore-fail').stdout);self.assertFalse(d['ok']);self.assertTrue(d['restoration_pending']);self.assertEqual(d['test_sets'],1);self.assertEqual(d['test_clears'],1)
 def test_cancelled_scan_restores_config_without_retrying(self):
  d=json.loads(self.run_cli('scan-cancel').stdout);self.assertFalse(d['ok']);self.assertTrue(d['abort']['ok']);self.assertTrue(d['restore']['configuration_matches']);self.assertTrue(d['restore']['serving_matches']);self.assertFalse(d['restoration_pending']);self.assertEqual(d['test_sets'],1)
 def test_scan_without_active_config_does_not_change_lock(self):
  d=json.loads(self.run_cli('scan-unlocked').stdout);self.assertTrue(d['ok']);self.assertEqual(d['test_sets'],0);self.assertEqual(d['test_clears'],0)
if __name__=='__main__':unittest.main()
