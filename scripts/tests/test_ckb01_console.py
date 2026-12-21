"""Native SMS/PDU/SQLite and radio contracts; no modem or sent messages."""
import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / 'packages/ckb01-modem/console'
PDU = '0004028121000862214121436523044f60597d'
PART1 = '0044028121000862214121436523080500032a02014f60'
PART2 = '0044028121000862214121436523080500032a0202597d'

class ConsoleContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='air5-console-test-')
        cls.bin = pathlib.Path(cls.tmp.name) / 'console-test'
        flags = subprocess.check_output(['pkg-config', '--cflags', '--libs',
                                         'gio-2.0', 'qmi-glib', 'json-c', 'sqlite3'], text=True).split()
        proc = subprocess.run(['cc', '-std=c11', '-D_GNU_SOURCE', '-Wall', '-Wextra',
                               '-Werror', '-I'+str(SRC), str(ROOT/'scripts/tests/fixtures/ckb01_console_harness.c'),
                               str(SRC/'sms.c'), str(SRC/'store.c'), str(SRC/'metrics.c'),
                               str(SRC/'wire.c'),
                               str(SRC/'vendor/pdu.c'), str(SRC/'vendor/ucs2_to_utf8.c'),
                               *flags, '-o', str(cls.bin)], text=True, capture_output=True)
        cls.build = proc

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.assertEqual(self.build.returncode, 0, 'Native console not implemented:\n'+self.build.stderr)
        self.dbdir = tempfile.TemporaryDirectory(prefix='air5-sms-db-')
        self.db = str(pathlib.Path(self.dbdir.name)/'sms.db')
        self.addCleanup(self.dbdir.cleanup)

    def run_cli(self, *args):
        p = subprocess.run([str(self.bin), *map(str,args)], text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def store(self, command, *args):
        return self.run_cli('store', self.db, command, *args)

    def ingest(self, pdu=PDU, idx=1, sim='SIM-A', storage='ME'):
        return self.store('ingest', sim, storage, idx, pdu, 1)

    def test_deliver_ucs2_and_scts_timezone(self):
        m = self.run_cli('decode', PDU)
        self.assertTrue(m['ok'])
        self.assertEqual(m['sender'], '12')
        self.assertEqual(m['text'], '你好')
        self.assertEqual(m['time_iso'], '2026-12-14T04:34:56Z')

    def test_conversation_summary_searches_all_history_and_isolates_sim(self):
        self.ingest()
        self.ingest(sim='SIM-B')
        r=self.store('conversations','SIM-A','你好')
        self.assertEqual(r['total'],1)
        self.assertEqual(r['conversations'][0]['contact'],'12')
        self.assertEqual(r['conversations'][0]['unread'],1)
        self.assertEqual(self.store('conversations','SIM-A','missing')['total'],0)

    def test_scs_proof_requires_raw_readback_and_observed_serving(self):
        raw=(928).to_bytes(2,'little')+(1).to_bytes(4,'little')+(504990).to_bytes(4,'little')+bytes([0,0,0,0,0,1])+bytes(58)
        proof={'ok':True,'operation':'lock','readback_matches':True,'serving_matches':True,
          'response':{'ok':True},'readback':{'ok':True,'config_type':0,'tlvs':{'11':raw.hex()}},
          'serving':{'ok':True,'sa':True,'pci':928,'arfcn':504990,'scs_khz':30,'nci':'21794766949','plmn':'46000','system_raw':{'unix_time':1797070000,'tlvs':{'5d':'01000000'}}}}
        self.assertTrue(self.run_cli('scs-proof',json.dumps(proof))['ok'])
        proof['serving']['scs_khz']=15
        self.assertFalse(self.run_cli('scs-proof',json.dumps(proof))['ok'])
        proof['serving']['scs_khz']=30;proof['serving_matches']=False
        self.assertFalse(self.run_cli('scs-proof',json.dumps(proof))['ok'])

    def test_scs_proof_accepts_n78_exact_identity_and_rejects_other_band(self):
        mask=bytearray(64);mask[77//8]=1<<(77%8)
        raw=(42).to_bytes(2,'little')+(1).to_bytes(4,'little')+(640000).to_bytes(4,'little')+mask
        proof={'ok':True,'readback_matches':True,'serving_matches':True,'response':{'ok':True},
          'readback':{'ok':True,'config_type':0,'tlvs':{'11':raw.hex()}},
          'serving':{'ok':True,'sa':True,'band':78,'pci':42,'arfcn':640000,'scs_khz':30,'nci':'12345','plmn':'46001',
                     'system_raw':{'unix_time':1797070000,'tlvs':{'5d':'01000000'}}}}
        self.assertEqual(self.run_cli('scs-proof',json.dumps(proof))['band'],78)
        proof['serving']['band']=41
        self.assertFalse(self.run_cli('scs-proof',json.dumps(proof))['ok'])

    def test_scs_history_matches_full_identity_not_pci_alone(self):
        r={'plmn':'46000','nci':'1','pci':0,'arfcn':533070,'scs_khz':30,'observed_at':100}
        for changes,expected in [({},True),({'nci':'2'},False),({'plmn':'46001'},False),({'scs_khz':15},False)]:
            s={**r,**changes}
            self.assertEqual(self.run_cli('scs-match',json.dumps(r),json.dumps(s),101)['ok'],expected)
        self.assertFalse(self.run_cli('scs-match',json.dumps(r),json.dumps(r),100+604801)['ok'])

    def test_gsm7_decoding(self):
        m = self.run_cli('decode', '000402812100006221412143652305e8329bfd06')
        self.assertEqual(m['text'], 'hello')

    def test_bad_pdu_stays_error_not_empty_message(self):
        for pdu in ['', '00', PDU[:-2], PDU+'00', 'gg', '0004ff8121']:
            self.assertFalse(self.run_cli('decode', pdu)['ok'], pdu)

    def test_unicode_send_multipart_and_local_number(self):
        r = self.run_cli('encode', '10086', '你好'*45, 42)
        self.assertTrue(r['ok'])
        self.assertEqual(r['parts'], 2)
        p = bytes.fromhex(r['pdus'][0])
        self.assertEqual(p[4], 0x81)
        self.assertIn(bytes.fromhex('0500032a0201'), p)

    def test_invalid_number_and_blank_send_rejected(self):
        self.assertFalse(self.run_cli('encode', '12;reboot', 'hello', 1)['ok'])
        self.assertFalse(self.run_cli('encode', '10086', '', 1)['ok'])

    def test_online_sqlite_backup_contains_committed_wal_records(self):
        self.ingest()
        target=str(pathlib.Path(self.dbdir.name)/'snapshot.db')
        self.assertTrue(self.store('backup',target)['ok'])
        r=self.run_cli('store',target,'list','SIM-A','','')
        self.assertEqual(r['total'],1)
        self.assertEqual(r['messages'][0]['text'],'你好')

    def test_ingest_is_durable_and_deduplicated(self):
        first = self.ingest()
        self.assertTrue(first['ok'])
        self.ingest()
        r = self.store('list', 'SIM-A', '', '')
        self.assertEqual(r['total'], 1)
        self.assertEqual(r['messages'][0]['text'], '你好')
        self.assertFalse(r['messages'][0]['is_read'])

    def test_same_pdu_in_two_stores_is_one_logical_message(self):
        self.ingest(storage='ME')
        self.ingest(storage='SM', idx=4)
        r = self.store('list', 'SIM-A', '', '')
        self.assertEqual(r['total'], 1)
        self.assertEqual(len(self.store('sources', 'SIM-A', r['messages'][0]['id'])['sources']), 2)

    def test_sim_isolation_and_search(self):
        self.ingest()
        self.ingest(sim='SIM-B')
        self.assertEqual(self.store('list', 'SIM-A', '你好', '')['total'], 1)
        self.assertEqual(self.store('list', 'SIM-A', 'missing', '')['total'], 0)
        self.assertEqual(self.store('list', 'SIM-B', '', '')['total'], 1)

    def test_out_of_order_multipart_completes_one_message(self):
        self.ingest(PART2, 2)
        r = self.store('list', 'SIM-A', '', '')
        self.assertFalse(r['messages'][0]['complete'])
        self.ingest(PART1, 1)
        r = self.store('list', 'SIM-A', '', '')
        self.assertEqual(r['total'], 1)
        self.assertEqual(r['messages'][0]['text'], '你好')
        self.assertTrue(r['messages'][0]['complete'])
        self.assertEqual(r['messages'][0]['parts'], 2)

    def test_read_mark_survives_repeat_import(self):
        self.ingest()
        mid = self.store('list','SIM-A','','')['messages'][0]['id']
        self.store('mark', 'SIM-A', mid, 1)
        self.ingest()
        self.assertTrue(self.store('list','SIM-A','','')['messages'][0]['is_read'])

    def test_deleted_archive_not_resurrected_but_reused_index_imports(self):
        self.ingest()
        mid = self.store('list','SIM-A','','')['messages'][0]['id']
        self.store('delete', 'SIM-A', mid)
        self.ingest()
        self.assertEqual(self.store('list','SIM-A','','')['total'], 0)
        self.ingest(PDU.replace('4f60597d','4f605978'),1)
        self.assertEqual(self.store('list','SIM-A','','')['total'], 1)

    def test_send_request_idempotency_and_conflict(self):
        one = self.store('reserve', 'SIM-A','request-1','10086','hello')
        self.assertTrue(one['new'])
        again = self.store('reserve', 'SIM-A','request-1','10086','hello')
        self.assertFalse(again['new'])
        self.assertEqual(one['id'],again['id'])
        bad = self.store('reserve','SIM-A','request-1','10086','other')
        self.assertFalse(bad['ok'])

    def test_partial_send_never_claims_success(self):
        m = self.store('reserve','SIM-A','request-1','10086','你好'*45)
        self.store('sent', 'SIM-A',m['id'],'partial',1,2,'timeout')
        r = self.store('list','SIM-A','','')['messages'][0]
        self.assertEqual(r['state'],'partial')
        self.assertEqual(r['sent_parts'],1)
        self.assertEqual(r['parts'],2)

    def test_txrx_units_unknown_chains_and_zero_tx(self):
        # RX0: tuned, -622 rx, -114 ECIO, -999 RSCP, -735 RSRP, phase0.
        raw = '1015000192fdffff8effffff19fcffff21fdffff000000001205000100000000'
        r = self.run_cli('txrx',raw)
        self.assertTrue(r['ok'])
        self.assertEqual(r['rx'][0]['power_dbm'],-62.2)
        self.assertEqual(r['rx'][0]['rsrp_dbm'],-73.5)
        self.assertEqual(r['rx'][0]['ecio_db'],-11.4)
        self.assertEqual(len(r['rx']),1)
        self.assertEqual(r['tx']['power_dbm'],0)

    def test_truncated_txrx_rejected(self):
        self.assertFalse(self.run_cli('txrx','10150001')['ok'])

    def test_invalid_nr_signal_does_not_hide_live_lte_metrics(self):
        raw={'ok':True,'tlvs':{'14':'b9f196fffaff','17':'00800080','18':'0080'}}
        r=self.run_cli('signal',json.dumps(raw))
        self.assertEqual(r['rat'],'lte');self.assertEqual(r['rsrp'],-106)
        self.assertAlmostEqual(r['sinr'],-.6)
        for invalid in ('0080','ff7f','01ff'):
            raw['tlvs']['17']=invalid+'0080'
            self.assertEqual(self.run_cli('signal',json.dumps(raw))['rat'],'lte')

    def test_valid_nr_signal_and_all_invalid_signal(self):
        raw={'ok':True,'tlvs':{'14':'b9f196fffaff','17':'a4ff2800','18':'f5ff'}}
        r=self.run_cli('signal',json.dumps(raw))
        self.assertEqual((r['rat'],r['rsrp'],r['sinr'],r['rsrq']),('nr',-92,4,-11))
        raw['tlvs']={'17':'00800080','18':'0080'}
        self.assertNotIn('rat',self.run_cli('signal',json.dumps(raw)))
        raw['ok']=False
        self.assertFalse(self.run_cli('signal',json.dumps(raw))['ok'])

    def test_wms_list_real_count_and_tag_layout(self):
        r=self.run_cli('wms-list','0200000007000000011200000000')
        self.assertEqual(r['entries'],[{'index':7,'tag':1},{'index':18,'tag':0}])
        for raw in ['020000000700000001','ffffffff','0000000000']:
            self.assertFalse(self.run_cli('wms-list',raw)['ok'])

    def test_wms_raw_requires_exact_length_and_keeps_original_tag(self):
        raw='0106'+(len(PDU)//2).to_bytes(2,'little').hex()+PDU
        r=self.run_cli('wms-raw',raw)
        self.assertEqual(r['pdu'],PDU)
        self.assertEqual(r['tag'],1)
        self.assertFalse(self.run_cli('wms-raw',raw[:-2])['ok'])

    def test_stored_and_transfer_events_decode_ack_transaction(self):
        self.assertEqual(self.run_cli('wms-event','1005000107000000')['index'],7)
        # TLV11: ack-required=0, transaction 0x1234, format6, raw PDU length.
        data='003412000006'+(len(PDU)//2).to_bytes(2,'little').hex()+PDU
        r=self.run_cli('wms-event','11'+(len(data)//2).to_bytes(2,'little').hex()+data)
        self.assertTrue(r['ack_required'])
        self.assertEqual(r['transaction'],0x1234)
        self.assertEqual(r['pdu'],PDU)

    def test_ascii_send_uses_gsm7_and_does_not_waste_unicode_parts(self):
        r=self.run_cli('encode','10086','hello',9)
        self.assertEqual(r['encoding'],'gsm7')
        self.assertTrue(r['pdus'][0].endswith('05e8329bfd06'))

    def test_live_n41_rf_enums_and_extended_32_bit_channel(self):
        r=self.run_cli('rf','010c03019eb40700','010c11000000')
        self.assertEqual(r['band'],41)
        self.assertEqual(r['arfcn'],504990)
        self.assertEqual(r['bandwidth_mhz'],100)

    def test_uim_iccid_preserves_nibbles_not_only_decimal_digits(self):
        # Matches the actual EF_ICCID returned by the running module.
        r=self.run_cli('iccid','0a009868200f6162af305198')
        self.assertEqual(r['iccid'],'898602f01626fa031589')
        self.assertFalse(self.run_cli('iccid','0b009868200f6162af305198')['ok'])

    def test_wms_missing_argument_fallback_supplies_explicit_tag(self):
        self.assertEqual(self.run_cli('wms-list-input',1,0)['tlvs'],'010100011101000012010001')
        self.assertEqual(self.run_cli('wms-list-input',1,1)['tlvs'],'010100011101000112010001')

if __name__ == '__main__':
    unittest.main()
