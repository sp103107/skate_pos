import tempfile, unittest, sqlite3, os, concurrent.futures
from pathlib import Path
from agreement_store import Store, sha
from agreement_registry import load_registry

ROOT=Path(os.environ['SKATE_DRAFT_MASTER_ROOT'])
class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'demo.sqlite3';self.s=Store(self.path,ROOT)
        self.t=self.s.registry['templates'];self.day='2026-12-03';self.terms='DEMO-TERMS'
        self.n=(ROOT/'documents'/self.t['C03-N']['pdf']).read_bytes();self.r=(ROOT/'documents'/self.t['C03-R']['pdf']).read_bytes()
        self.art=(self.n,self.r,b'SYNTHETIC NOTICE',b'SYNTHETIC ROSTER')
        self.p=dict(participant_ref='DEMO-ADULT',venue_id='DEMO-V',session_id='DEMO-S',activity_date=self.day,guardian_authority_attested=None,mode='SYNTHETIC_ONLY',instance_id='DEMO-I1',signer_attribution='DEMO-ADULT',signer_capacity='A',signed_at_with_offset=self.day+'T18:00:00-05:00',rental_ticket_ref='DEMO-T1',retained_copy_ref='DEMO-COPY',notice_issue_id='DEMO-N',notice_version=self.t['C03-N']['version'],roster_id='DEMO-R',roster_version=self.t['C03-R']['version'],sheet_number=1,row_number=10,notice_filled_artifact_sha256=sha(self.art[2]),signed_roster_sha256=sha(self.art[3]),staff_reference='DEMO-STAFF',minor_age=None,read_notice_attested=True,staff_review_attested=True)
        self.scope(self.p)
    def tearDown(self):self.s.close();self.tmp.cleanup()
    def scope(self,p):self.s.stage_scope(p['venue_id'],p['session_id'],p['activity_date'],p['rental_ticket_ref'],p['participant_ref'],self.terms)
    def submit(self,p=None,art=None):return self.s.admit('PAPER_ROSTER',p or self.p,art or self.art,self.terms)
    def another(self,**kw):return {**self.p,'instance_id':'DEMO-I2','participant_ref':'DEMO-B','signer_attribution':'DEMO-B','rental_ticket_ref':'DEMO-T2',**kw}
    def individual(self,instance='DEMO-DIGITAL'):
        t=self.t['C01'];rendered=(ROOT/'documents'/t['pdf']).read_bytes();signed=b'SYNTHETIC INDIVIDUAL';e=dict(instance_id=instance,template_id='C01',template_version=t['version'],rendered_sha256=sha(rendered),signed_artifact_sha256=sha(signed),signer_attribution=self.p['participant_ref'],signer_capacity='ADULT_PARTICIPANT',signed_at_with_offset=self.p['signed_at_with_offset'],rental_ticket_ref=self.p['rental_ticket_ref'],source_channel='ELECTRONIC',retained_copy_ref='DEMO-COPY',consent_to_electronic_process_if_applicable=True,mode='SYNTHETIC_ONLY');return {**{k:self.p[k] for k in ('participant_ref','venue_id','session_id','activity_date','guardian_authority_attested','mode')},'evidence':e},(rendered,signed)
    def status(self):return self.s.status('DEMO-V','DEMO-S','DEMO-T1','DEMO-ADULT')
    def count(self,t):return self.s.db.execute('SELECT count(*) FROM '+t).fetchone()[0]
    def test_paper(self):self.assertEqual(self.submit()['status'],'SYNTHETIC_REVIEW_ONLY');self.assertFalse(self.status()['checkout_authorized'])
    def test_individual(self):r,a=self.individual();self.assertFalse(self.s.admit('INDIVIDUAL',r,a,self.terms)['checkout_authorized'])
    def test_replay(self):self.submit();self.assertTrue(self.submit()['replay']);self.assertEqual(self.count('agreement_events'),1)
    def test_conflicting_replay(self):self.submit();self.assertRaises(ValueError,self.submit,{**self.p,'row_number':9})
    def test_cross_channel_duplicate(self):self.submit();r,a=self.individual();self.assertRaises(sqlite3.IntegrityError,self.s.admit,'INDIVIDUAL',r,a,self.terms);self.assertEqual(self.count('artifacts'),2)
    def test_row_duplicate_rollback(self):self.submit();p=self.another();self.scope(p);self.assertRaises(sqlite3.IntegrityError,self.submit,p);self.assertEqual(self.count('agreement_evidence'),1)
    def test_second_row(self):self.submit();p=self.another(row_number=9);self.scope(p);self.submit(p);self.assertEqual(self.count('agreement_evidence'),2)
    def test_sheet_conflict(self):self.submit();p=self.another(row_number=9,signed_roster_sha256=sha(b'SYNTHETIC DIFFERENT'));self.scope(p);self.assertRaises(ValueError,self.submit,p,(*self.art[:3],b'SYNTHETIC DIFFERENT'))
    def test_notice_conflict(self):self.submit();p=self.another(sheet_number=2,notice_filled_artifact_sha256=sha(b'SYNTHETIC DIFFERENT'));self.scope(p);self.assertRaises(ValueError,self.submit,p,(*self.art[:2],b'SYNTHETIC DIFFERENT',self.art[3]))
    def test_scope_mismatch(self):self.assertRaises(ValueError,self.submit,{**self.p,'session_id':'DEMO-WRONG'})
    def test_venue_mismatch(self):self.assertRaises(ValueError,self.submit,{**self.p,'venue_id':'DEMO-WRONG'})
    def test_terms_mismatch(self):self.assertRaises(ValueError,self.s.admit,'PAPER_ROSTER',self.p,self.art,'DEMO-WRONG')
    def test_date_mismatch(self):self.assertRaises(ValueError,self.submit,{**self.p,'activity_date':'2026-12-04'})
    def test_row_11(self):self.assertRaises(ValueError,self.submit,{**self.p,'row_number':11})
    def test_wrong_hash(self):self.assertRaises(ValueError,self.submit,{**self.p,'signed_roster_sha256':'0'*64})
    def test_guardian(self):self.assertRaises(ValueError,self.submit,{**self.p,'signer_capacity':'P','minor_age':10})
    def test_live(self):self.assertRaises(ValueError,self.submit,{**self.p,'mode':'LIVE'})
    def test_non_synthetic_artifact(self):self.assertRaises(ValueError,self.submit,{**self.p,'signed_roster_sha256':sha(b'not synthetic')},(*self.art[:3],b'not synthetic'))
    def test_missing(self):self.assertEqual(self.status()['status'],'MISSING')
    def test_revoke(self):self.submit();self.s.event('DEMO-E','DEMO-I1','REVOKED','DEMO-STAFF','DEMO-REASON');self.assertEqual(self.status()['status'],'REVOKED');self.assertFalse(self.submit()['checkout_authorized'])
    def test_correction(self):self.submit();self.s.event('DEMO-E','DEMO-I1','CORRECTION_REQUESTED','DEMO-STAFF','DEMO-REASON');self.assertEqual(self.status()['status'],'CORRECTION_REQUIRED')
    def test_event_replay(self):self.submit();args=('DEMO-E','DEMO-I1','REVIEWED','DEMO-STAFF','DEMO-REASON');self.s.event(*args);self.s.event(*args);self.assertEqual(self.count('agreement_events'),2);self.assertRaises(ValueError,self.s.event,*args[:-1],'DEMO-DIFFERENT')
    def test_approval_denied(self):self.assertRaises(sqlite3.IntegrityError,self.s.db.execute,"INSERT INTO agreement_approvals VALUES ('A','C01','0.4.0-draft','INDIVIDUAL','V','R','2026','2027')")
    def test_immutability(self):self.submit();self.assertRaises(sqlite3.IntegrityError,self.s.db.execute,'DELETE FROM agreement_evidence');self.assertRaises(sqlite3.IntegrityError,self.s.db.execute,"UPDATE artifacts SET bytes=x'00'")
    def test_reopen(self):self.submit();self.s.close();self.s=Store(self.path,ROOT);self.assertEqual(self.status()['status'],'SYNTHETIC_REVIEW_ONLY');self.assertEqual(self.count('agreement_template_versions'),4)
    def test_backup(self):self.submit();p=Path(self.tmp.name)/'backup.sqlite3';self.s.backup(p);self.assertRaises(FileExistsError,self.s.backup,p)
    def test_restore(self):
        self.submit();p=Path(self.tmp.name)/'backup.sqlite3';self.s.backup(p)
        # compare complete logical rows, including content hashes
        with Store(p,ROOT) as b:
            for t in ('agreement_evidence','agreement_events','artifacts','agreement_roster_rows','agreement_template_versions'):
                self.assertEqual([tuple(x) for x in self.s.db.execute('SELECT * FROM '+t)],[tuple(x) for x in b.db.execute('SELECT * FROM '+t)])
    def test_wrong_db(self):p=Path(self.tmp.name)/'other.sqlite3';sqlite3.connect(p).close();self.assertRaises(ValueError,Store,p,ROOT)
    def test_fk(self):self.assertEqual(self.s.db.execute('PRAGMA foreign_keys').fetchone()[0],1);self.assertRaises(sqlite3.IntegrityError,self.s.event,'DEMO-E','DEMO-UNKNOWN','REVIEWED','DEMO-STAFF','DEMO-REASON')
    def test_parallel_conflict(self):
        p=self.another();self.scope(p)
        def worker(row):
            with Store(self.path,ROOT) as s:
                try:s.admit('PAPER_ROSTER',row,self.art,self.terms);return 'OK'
                except sqlite3.IntegrityError:return 'CONFLICT'
        with concurrent.futures.ThreadPoolExecutor(2) as ex:self.assertEqual(sorted(ex.map(worker,[self.p,p])),['CONFLICT','OK'])
        self.assertEqual(self.count('agreement_evidence'),1)
    def test_corrupt_artifact_hold(self):
        self.submit();self.s.db.execute('DROP TRIGGER immutable_artifacts_update');self.s.db.execute("UPDATE artifacts SET bytes=x'00'")
        self.assertEqual(self.status()['status'],'HOLD_ARTIFACT_INTEGRITY');self.assertFalse(self.status()['checkout_authorized'])
    def test_missing_artifact_hold(self):
        self.submit();self.s.db.execute('PRAGMA foreign_keys=OFF');self.s.db.execute('DROP TRIGGER immutable_artifacts_delete');self.s.db.execute('DELETE FROM artifacts')
        self.assertEqual(self.status()['status'],'HOLD_ARTIFACT_INTEGRITY')
    def test_unsupported_version(self):
        self.s.db.execute('PRAGMA user_version=99');self.assertRaises(ValueError,Store,self.path,ROOT)
    def test_300_participants(self):
        for i in range(300):
            who='DEMO-P'+str(i);p=self.another(instance_id='DEMO-I'+str(i+100),participant_ref=who,signer_attribution=who,rental_ticket_ref='DEMO-T'+str(i+100),sheet_number=i//10+1,row_number=i%10+1)
            signed=('SYNTHETIC SHEET '+str(i//10+1)).encode();p['signed_roster_sha256']=sha(signed)
            self.scope(p);self.submit(p,(*self.art[:3],signed))
        self.assertEqual(self.count('agreement_evidence'),300);self.assertEqual(self.count('agreement_roster_sheets'),30);self.assertEqual(self.count('agreement_roster_rows'),300)
if __name__=='__main__':unittest.main()
