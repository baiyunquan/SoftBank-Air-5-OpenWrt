"""Host execution of the LTE lab's actual AF encoder; never contacts hardware."""
import json,pathlib,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
class LteLabWire(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory(prefix='air5-lte-wire-');cls.bin=pathlib.Path(cls.tmp.name)/'lab-test'
  flags=subprocess.check_output(['pkg-config','--cflags','--libs','qmi-glib','qrtr-glib','json-c'],text=True).split()
  r=subprocess.run(['cc','-std=c11','-D_GNU_SOURCE','-ffunction-sections','-fdata-sections','-Wall','-Wextra','-Werror','-I'+str(ROOT/'packages/ckb01-modem/src'),str(ROOT/'scripts/tests/fixtures/ckb01_lte_lab_harness.c'),str(ROOT/'packages/ckb01-modem/src/codec.c'),'-Wl,--gc-sections',*flags,'-o',str(cls.bin)],capture_output=True,text=True)
  if r.returncode:raise AssertionError(r.stderr)
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def encode(self,pci,freq,clear=0):return json.loads(subprocess.check_output([str(self.bin),str(pci),str(freq),str(clear)],text=True))
 def test_lte_set_uses_u16_pci_earfcn_and_enforce(self):
  r=self.encode(136,1300);self.assertTrue(r['ok']);self.assertEqual(r['encoded_list'],'0188001405')
 def test_clear_retains_enforce_and_empty_count(self):
  r=self.encode(0,0,1);self.assertTrue(r['ok']);self.assertEqual(r['encoded_list'],'00')
 def test_earfcn_is_not_accidentally_encoded_as_u32(self):
  self.assertEqual(len(bytes.fromhex(self.encode(503,65535)['encoded_list'])),5)
if __name__=='__main__':unittest.main()
