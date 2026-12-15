"""Real private ubusd + C daemon contracts; no hardware and no radio writes."""
import getpass
import sqlite3
import json
import os
import pathlib
import subprocess
import tempfile
import time
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[2]

class DaemonContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p=subprocess.run(['bash',str(ROOT/'scripts/build-ckb01-console-host.sh')],text=True,capture_output=True)
        cls.build=p
        cls.bin=pathlib.Path(p.stdout.strip().splitlines()[-1]) if p.returncode==0 else None

    def setUp(self):
        self.assertEqual(self.build.returncode,0,self.build.stderr)
        self.tmp=tempfile.TemporaryDirectory(prefix='air5-daemon-')
        self.addCleanup(self.tmp.cleanup)
        self.path=pathlib.Path(self.tmp.name)
        self.sock=str(self.path/'ubus.sock')
        cache=self.bin.parent
        prefix=cache/'native'
        self.env={**os.environ,'LD_LIBRARY_PATH':str(prefix/'lib'),'CKB01_RADIO_DIR':str(self.path)}
        acl=self.path/'acl';acl.mkdir()
        f=acl/'test.json'
        f.write_text(json.dumps({'user':getpass.getuser(),'publish':['ckb01.*'],
                                'access':{'ckb01.*':{'methods':['*']}}}))
        if os.geteuid()!=0:
            subprocess.run(['sudo','-n','chown','0:0',str(f)],check=True)
        self.bus=subprocess.Popen([str(prefix/'sbin/ubusd'),'-A',str(acl),'-s',self.sock],env=self.env,
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop,self.bus)
        for _ in range(100):
            if pathlib.Path(self.sock).exists():break
            time.sleep(.02)
        self.cli=str(prefix/'bin/ubus')
        self.log=open(self.path/'daemon.log','w+')
        self.addCleanup(self.log.close)
        self.proc=subprocess.Popen([str(self.bin),'--ubus',self.sock,'--db',str(self.path/'sms.db'),
                                    '--state-dir',str(self.path),'--cli','/not/a/real/modem'],env=self.env,
                                   stdout=self.log,stderr=self.log)
        self.addCleanup(self.stop,self.proc)
        for _ in range(100):
            p=subprocess.run([self.cli,'-s',self.sock,'list','ckb01.modem'],env=self.env,text=True,capture_output=True)
            if p.returncode==0 and 'ckb01.modem' in p.stdout:return
            if self.proc.poll() is not None:break
            time.sleep(.03)
        self.log.flush();self.log.seek(0)
        self.fail('daemon failed to publish: '+self.log.read())

    @staticmethod
    def stop(p):
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:p.kill();p.wait()

    def call(self,obj,method,args=None):
        p=subprocess.run([self.cli,'-s',self.sock,'call',obj,method,json.dumps(args or {})],
                         env=self.env,text=True,capture_output=True,timeout=3)
        self.assertEqual(p.returncode,0,p.stderr)
        return json.loads(p.stdout)

    def test_cached_status_available_without_modem(self):
        r=self.call('ckb01.modem','status')
        self.assertEqual(r['api_version'],1)
        self.assertFalse(r['control_ready'])
        self.assertTrue(r['capabilities']['lock']['lte'])
        self.assertTrue(r['capabilities']['lock']['nr_sa'])

    def test_offline_transport_and_invalid_rat_rejected_before_any_process(self):
        for rat,band in [('lte',41),('nr',78),('nsa',41)]:
            r=self.call('ckb01.cell','start',{'action':'lock','rat':rat,'band':band,'pci':1,'arfcn':640000,'scs':30})
            self.assertEqual(r['code'],'INVALID_RAT' if rat=='nsa' else 'TRANSPORT_OFFLINE')

    def test_recovery_is_not_blocked_by_unknown_serving_rat(self):
        r=self.call('ckb01.cell','start',{'action':'recover','rat':'unknown'})
        self.assertEqual(r['code'],'TRANSPORT_OFFLINE')

    def test_radio_object_can_read_cache_and_blocks_offline_writes(self):
        r=self.call('ckb01.radio','read');self.assertEqual(r['code'],'TRANSPORT_OFFLINE');self.assertIn('job',r)
        for method in ['apply','restore','defaults']:
            self.assertEqual(self.call('ckb01.radio',method,{'config':{}})['code'],'TRANSPORT_OFFLINE')

    def test_sms_can_read_archive_without_sim_but_cannot_send(self):
        self.assertTrue(self.call('ckb01.sms','list',{'iccid':'old-card'})['ok'])
        r=self.call('ckb01.sms','send',{'recipient':'10086','text':'test','request_id':'offline-test'})
        self.assertEqual(r['code'],'TRANSPORT_OFFLINE')

    def test_unknown_job_and_unknown_action_are_explicit(self):
        self.assertEqual(self.call('ckb01.job','get',{'id':'no-job'})['code'],'NOT_FOUND')
        self.assertEqual(self.call('ckb01.cell','start',{'action':'reboot'})['code'],'INVALID_ACTION')

    def test_restart_never_resubmits_ambiguous_outgoing_sms(self):
        self.stop(self.proc)
        db=sqlite3.connect(self.path/'sms.db')
        db.execute("INSERT INTO messages(iccid,contact,direction,text,ts,state,request_id) VALUES('card','10086','sent','hello',1,'sending','request-1')")
        db.commit();db.close()
        self.proc=subprocess.Popen([str(self.bin),'--ubus',self.sock,'--db',str(self.path/'sms.db'),
                                    '--state-dir',str(self.path),'--cli','/not/a/real/modem'],env=self.env,
                                   stdout=self.log,stderr=self.log)
        self.addCleanup(self.stop,self.proc)
        for _ in range(100):
            try:
                r=self.call('ckb01.sms','list',{'iccid':'card'})
                if r['messages'][0]['state']=='unknown':break
            except (AssertionError,IndexError):pass
            time.sleep(.03)
        self.assertEqual(r['messages'][0]['state'],'unknown')
        self.assertIn('outcome unknown',r['messages'][0]['error'])

    def test_restart_retains_job_evidence_and_marks_interrupted_work(self):
        self.stop(self.proc)
        jobs=self.path/'ckb01-jobs';jobs.mkdir(exist_ok=True)
        jid='fce1dbdf-25ea-4d71-b78e-ed78e5aa5abe'
        (jobs/jid).write_text(json.dumps({'id':jid,'action':'scan','state':'running','started_at':10,
           'host_boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()}))
        scanid='e62181b7-cb8c-4248-a6fd-e86bc1660048'
        (jobs/scanid).write_text(json.dumps({'id':scanid,'action':'scan','state':'complete','started_at':5,
           'host_boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
           'result':{'ok':True,'cells':[{'pci':0,'arfcn':504990}]}}))
        self.proc=subprocess.Popen([str(self.bin),'--ubus',self.sock,'--db',str(self.path/'sms.db'),
                                    '--state-dir',str(self.path),'--cli','/not/a/real/modem'],env=self.env,
                                   stdout=self.log,stderr=self.log)
        self.addCleanup(self.stop,self.proc)
        for _ in range(60):
            try:
                r=self.call('ckb01.job','get',{'id':jid})
                if r.get('state'):break
            except AssertionError:pass
            time.sleep(.02)
        self.assertEqual(r.get('state'),'failed',r)
        self.assertEqual(r['result']['code'],'SERVICE_RESTARTED')
        self.assertEqual(self.call('ckb01.cell','job')['id'],jid)
        self.assertEqual(self.call('ckb01.cell','status')['last_scan']['id'],scanid)

    def test_idle_service_stops_without_waiting_for_poll_interval(self):
        self.proc.terminate()
        try:self.proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:self.fail('idle daemon delayed shutdown until next poll')

if __name__=='__main__':unittest.main()
