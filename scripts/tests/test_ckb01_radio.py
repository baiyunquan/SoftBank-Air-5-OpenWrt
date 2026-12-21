"""CKB01 policy wire, persistent transaction and real C worker with mocked QMI/netifd."""
import json,os,pathlib,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
SRC=ROOT/'packages/ckb01-modem/src'
DEFAULT={'mode':'auto','nr_mode':'both','order':['nr','lte'],'lte_bands':'all','nr_sa_bands':'all','nr_nsa_bands':'all'}
class RadioPolicy(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();d=pathlib.Path(cls.tmp.name);cls.exe=d/'radio'
  flags=subprocess.check_output(['pkg-config','--cflags','--libs','qmi-glib','qrtr-glib','json-c'],text=True).split()
  subprocess.run(['cc','-std=c11','-D_GNU_SOURCE','-Wall','-Wextra','-Werror','-O1','-I'+str(SRC),'-DCKB01_RADIO_WAIT_US=20000',*[f'-D{key}="{d/name}"' for key,name in [('CKB01_POLICY_LOCK','policy.lock'),('CKB01_RADIO_LOCK','radio.lock'),('CKB01_WRITER_LOCK','writer.lock')]],str(ROOT/'scripts/tests/fixtures/ckb01_radio_harness.c'),*[str(x) for x in SRC.glob('*.c') if x.name!='main.c'],'-Wl,--wrap=request','-Wl,--wrap=execute','-Wl,--wrap=g_spawn_sync',*flags,'-o',str(cls.exe)],check=True)
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def setUp(self):
  self.tmpdir=tempfile.TemporaryDirectory();self.addCleanup(self.tmpdir.cleanup);self.d=pathlib.Path(self.tmpdir.name)
 def run_worker(self,scenario,config=None,clear=False):
  p=self.d/'request.json';p.write_text(json.dumps({'config':config or DEFAULT,'clear_cell_lock':clear}))
  r=subprocess.run([str(self.exe),scenario,str(p)],env={**os.environ,'CKB01_RADIO_DIR':str(self.d)},text=True,capture_output=True,timeout=15)
  self.assertEqual(r.returncode,0,r.stderr);return json.loads(r.stdout)
 def test_live_shape_decode(self):
  r=self.run_worker('decode');self.assertEqual(r['mode'],'auto');self.assertEqual(r['nr_mode'],'sa');self.assertEqual(r['nr_sa_bands'],[41]);self.assertEqual(r['order'],['nr','lte'])
 def test_strict_supported_band_mode_order_validation(self):
  for patch in [{'mode':None},{'nr_mode':None},{'mode':'usb'},{'nr_mode':'x'},{'mode':'sa','nr_mode':'nsa'},{'order':['nr','nr']},{'nr_sa_bands':[79]},{'lte_bands':[]},{'lte_bands':[3,3]},{'nr_sa_bands':[78.0]}]:
   r=subprocess.run([str(self.exe),'validate',json.dumps({**DEFAULT,**patch})],text=True,capture_output=True);self.assertFalse(json.loads(r.stdout)['ok'],patch)
 def test_all_means_supported_bits_not_empty_mask(self):
  r=subprocess.run([str(self.exe),'validate',json.dumps(DEFAULT)],text=True,capture_output=True);d=json.loads(r.stdout);self.assertEqual(d['nr_sa_bands'],[1,3,8,41,77,78]);self.assertEqual(d['lte_bands'],[1,3,8,41,42])
 def test_apply_commits_after_readback_registration_and_data(self):
  r=self.run_worker('success');self.assertTrue(r['ok'],r);self.assertEqual(r['steps'],['applying','readback','registered','data_restored','complete']);self.assertEqual(r['test_downs'],1);self.assertEqual(r['test_ups'],1);self.assertEqual(r['test_clears'],0);self.assertTrue((self.d/'radio-previous.json').exists());self.assertFalse(json.loads((self.d/'radio-transaction.json').read_text())['pending'])
 def test_clear_flag_requires_explicit_boolean(self):
  r=self.run_worker('success',{**DEFAULT,'mode':'lte'},'false');self.assertEqual(r['code'],'INVALID_CONFIG');self.assertEqual(r['test_clears'],0);self.assertEqual(r['test_downs'],0)
 def test_conflict_does_not_stop_data_or_write_radio(self):
  r=self.run_worker('success',{**DEFAULT,'mode':'lte'});self.assertEqual(r['code'],'CELL_LOCK_CONFLICT');self.assertEqual(r['test_sets'],0);self.assertEqual(r['test_downs'],0);self.assertEqual(r['test_clears'],0)
 def test_explicit_clear_allows_lte_and_gets_lte_serving(self):
  r=self.run_worker('success',{**DEFAULT,'mode':'lte'},True);self.assertTrue(r['ok'],r);self.assertEqual(r['test_clears'],1);self.assertEqual(r['serving']['rat'],'lte');self.assertEqual(r['test_ssp']['tlvs']['11'],'1000');self.assertEqual(r['test_ssp']['tlvs']['1c'],'02080c')
 def test_network_failure_restores_raw_policy_and_original_cell(self):
  r=self.run_worker('network-fail',{**DEFAULT,'mode':'lte'},True);self.assertFalse(r['ok']);self.assertFalse(r['pending'],r);self.assertEqual(r['phase'],'rolled_back');self.assertEqual(r['test_nr_sets'],1);self.assertEqual(r['test_ssp']['tlvs']['11'],'5000');self.assertEqual(r['test_ssp']['tlvs']['2b'],'02000000')
  failed=r['failure_snapshot'];self.assertEqual(failed['code'],'NETWORK_TIMEOUT');self.assertEqual(failed['serving']['rat'],'lte');self.assertFalse(failed['network']['up']);self.assertEqual(failed['candidate']['nas']['tlvs']['11'],'1000');self.assertEqual(r['serving']['rat'],'nr')
  self.assertEqual(json.loads((self.d/'radio-transaction.json').read_text())['failure_snapshot'],failed)
 def test_readback_mismatch_rolls_back(self):
  r=self.run_worker('mismatch');self.assertFalse(r['ok']);self.assertEqual(r['code'],'READBACK_MISMATCH');self.assertFalse(r['pending']);self.assertEqual(r['test_ssp']['tlvs']['2b'],'02000000')
 def test_cancel_during_set_rolls_back(self):
  r=self.run_worker('cancel');self.assertFalse(r['ok']);self.assertFalse(r['pending']);self.assertEqual(r['phase'],'rolled_back')
 def test_session_boot_uses_committed_policy_not_auto_constant(self):
  self.run_worker('success',{**DEFAULT,'mode':'lte'},True);r=self.run_worker('boot');self.assertTrue(r['ok']);self.assertEqual(r['test_ssp']['tlvs']['11'],'1000');self.assertEqual(r['test_ssp']['tlvs']['1c'],'02080c')
 def test_defaults_changes_band_lists_and_preserves_mode_strategy(self):
  r=self.run_worker('defaults');self.assertTrue(r['ok'],r);self.assertEqual(r['test_ssp']['tlvs']['11'],'5000');self.assertEqual(r['test_ssp']['tlvs']['2b'],'02000000')
 def test_boot_same_values_does_not_send_set(self):
  r=self.run_worker('decode');(self.d/'radio.json').write_text(json.dumps({'version':1,'nas':r['test_ssp']}));r=self.run_worker('boot');self.assertTrue(r['ok']);self.assertEqual(r['test_sets'],0)
 def test_interrupted_recovery_restores_original_before_next_dial(self):
  r=self.run_worker('success',{**DEFAULT,'mode':'lte'},True);j=json.loads((self.d/'radio-transaction.json').read_text());j.update(pending=True,pid=99999999,cells_changed=True);(self.d/'radio-transaction.json').write_text(json.dumps(j));r=self.run_worker('boot');self.assertTrue(r['ok'],r);self.assertEqual(r['test_ssp']['tlvs']['11'],'5000');self.assertEqual(r['test_nr_sets'],1);self.assertFalse(json.loads((self.d/'radio-transaction.json').read_text())['pending'])
 def test_whole_board_boot_does_not_replay_old_cell_lock(self):
  self.run_worker('success',{**DEFAULT,'mode':'lte'},True);j=json.loads((self.d/'radio-transaction.json').read_text());j.update(pending=True,pid=99999999,cells_changed=True,host_boot_id='old-boot');(self.d/'radio-transaction.json').write_text(json.dumps(j));r=self.run_worker('boot');self.assertTrue(r['ok'],r);self.assertEqual(r['test_nr_sets'],0)
 def test_restore_previous_has_exact_original_masks_and_nr_mode(self):
  self.run_worker('success');r=self.run_worker('restore');self.assertTrue(r['ok'],r);self.assertEqual(r['test_ssp']['tlvs']['2b'],'02000000');self.assertEqual(r['test_ssp']['tlvs']['2c'][10:12],'01')
if __name__=='__main__':unittest.main()
