import sqlite3, tempfile, unittest, os, concurrent.futures
from pathlib import Path
from contextlib import closing
from core_session_adapter import Overlay, clone_fixture, connect
from agreement_store import Store
ROOT=Path(__file__).parent
DAY='2026-12-04'; START=DAY+'T18:00:00-05:00'; END=DAY+'T20:00:00-05:00'
V='DEMO-V'; S='DEMO-S'; T='DEMO-T'; P='DEMO-P'; TERMS='DEMO-TERMS'
def fixture(path,n=1):
    # Exact pinned DDL; manually seeded r03 projection, not execution of A01 migration.
    with closing(sqlite3.connect(path)) as db:
        for name in ('r01_sqlite','r02_spine','r03_assets'):db.executescript((ROOT/'fixtures'/ (name+'.sql')).read_text())
        db.execute('ALTER TABLE asset_events ADD COLUMN asset_id TEXT')
        db.execute("INSERT INTO runtime_meta VALUES ('schema_level','\"r03\"',?)",(START,))
        db.execute("INSERT INTO runtime_meta VALUES ('pos_db02_synthetic_fixture','\"SYNTHETIC_ONLY\"',?)",(START,))
        db.execute('INSERT INTO organizations VALUES (?,?,?,?,?)',('DEMO-OWNER','Synthetic','ASSET_OWNER',1,START))
        db.execute('INSERT INTO locations VALUES (?,?,?,?,?,?)',(V,'Synthetic','RINK',None,1,START))
        db.execute('INSERT INTO locations VALUES (?,?,?,?,?,?)',('DEMO-OTHER','Synthetic','RINK',None,1,START))
        for i in range(n):
            pid=f'DEMO-SKT-{i:04}'
            db.execute('''INSERT INTO skate_pairs(pair_id,owner_org_id,size_system,size_value,category,home_location_id,current_location_id,custodian_org_id,availability_state,maintenance_state,lifecycle_state,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',(pid,'DEMO-OWNER','US_MENS','9','HOCKEY',V,V,'DEMO-OWNER','AVAILABLE','OK','ACTIVE',START,START))
            for side in ('L','R'):
                aid=pid+'-'+side
                db.execute('INSERT INTO skate_components(component_id,pair_id,side,label_identifier,component_condition,current_location_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',(aid,pid,side,aid,'GOOD',V,START,START))
                db.execute('INSERT INTO assets(asset_id,asset_kind,size_system,size_value,side,category,condition,availability_state,current_location_id,origin_pair_id,origin_component_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',(aid,'SKATE_BOOT','US_MENS','9',side,'HOCKEY','GOOD','AVAILABLE',V,pid,aid,START,START))
                db.execute('INSERT INTO asset_identifiers VALUES (?,?,?,?,?,?)',(aid,aid,'LABEL',1,START,None))
        db.commit()

def snapshot(path):
    with closing(connect(path,True)) as db:return {t:[tuple(r) for r in db.execute('SELECT * FROM '+t+' ORDER BY rowid')] for t in ('assets','asset_identifiers','skate_pairs','skate_components','asset_events','custody_assignments','runtime_meta','locations','organizations')}
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name)/'base.sqlite';self.copy=Path(self.tmp.name)/'copy.sqlite';fixture(self.base);self.before=snapshot(self.base);clone_fixture(self.base,self.copy);self.o=Overlay(self.copy)
    def tearDown(self):self.o.close();self.tmp.cleanup()
    def session(self):return self.o.session(S,V,DAY,TERMS,START,END)
    def ticket(self):self.session();return self.o.ticket(T,S,[P])
    def pair(self):return self.o.pair('DEMO-SKT-0000',V)
    def test_copy_preserves(self):self.assertEqual(snapshot(self.copy),self.before);self.assertEqual(snapshot(self.base),self.before)
    def test_clone_refuses_existing(self):self.assertRaises(FileExistsError,clone_fixture,self.base,self.copy)
    def test_unmarked(self):
        with closing(connect(self.base)) as db:db.execute("DELETE FROM runtime_meta WHERE meta_key='pos_db02_synthetic_fixture'")
        self.assertRaises(ValueError,clone_fixture,self.base,Path(self.tmp.name)/'bad.sqlite')
    def test_migration_idempotent(self):
        with Overlay(self.copy) as o:self.assertEqual(o.db.execute('SELECT count(*) FROM pos_overlay_version').fetchone()[0],1)
    def test_session_replay(self):self.assertFalse(self.session());self.assertTrue(self.session());self.assertRaises(ValueError,self.o.session,S,V,DAY,'DEMO-OTHER',START,END)
    def test_invalid_venue(self):self.assertRaises(ValueError,self.o.session,S,'DEMO-MISSING',DAY,TERMS,START,END)
    def test_invalid_time(self):self.assertRaises(ValueError,self.o.session,S,V,DAY,TERMS,END,START)
    def test_offset(self):self.assertRaises(ValueError,self.o.session,S,V,DAY,TERMS,DAY+'T18:00:00',END)
    def test_live_refs(self):self.assertRaises(ValueError,self.o.session,'REAL',V,DAY,TERMS,START,END)
    def test_ticket_scope(self):self.ticket();self.assertEqual(self.o.scope(T,P),(V,S,DAY,T,P,TERMS))
    def test_ticket_replay(self):self.assertFalse(self.ticket());self.assertTrue(self.ticket());self.assertRaises(ValueError,self.o.ticket,T,S,['DEMO-OTHER'])
    def test_duplicate_participants(self):self.session();self.assertRaises(ValueError,self.o.ticket,T,S,[P,P]);self.assertEqual(self.o.db.execute('SELECT count(*) FROM pos_tickets').fetchone()[0],0)
    def test_unknown_participant(self):self.ticket();self.assertRaises(ValueError,self.o.scope,T,'DEMO-OTHER')
    def test_closed(self):self.ticket();self.o.close_session(S,'DEMO-STAFF',END);self.assertRaises(ValueError,self.o.scope,T,P);self.assertRaises(ValueError,self.o.ticket,'DEMO-NEW',S,[P])
    def test_pair(self):r=self.pair();self.assertEqual(r['status'],'SYNTHETIC_CANDIDATE_ONLY');self.assertEqual(len(r['asset_ids']),2);self.assertFalse(r['checkout_authorized'])
    def test_pair_held(self):self.o.db.execute("UPDATE assets SET availability_state='HELD' WHERE side='R'");self.assertEqual(self.pair()['status'],'HOLD')
    def test_pair_maintenance_hold(self):
        self.o.db.execute("UPDATE skate_pairs SET maintenance_state='INSPECTION_DUE'");self.assertIn('PAIR_MAINTENANCE_OR_LIFECYCLE_HOLD',self.pair()['reasons'])
    def test_pair_location(self):self.assertEqual(self.o.pair('DEMO-SKT-0000','DEMO-OTHER')['status'],'HOLD')
    def test_label_retired(self):self.o.db.execute('UPDATE asset_identifiers SET active=0');self.assertIn('LABEL_CONFLICT',self.pair()['reasons'])
    def test_lineage(self):self.o.db.execute("UPDATE assets SET origin_component_id=NULL WHERE side='R'");self.assertIn('LINEAGE_OR_SIDE_CONFLICT',self.pair()['reasons'])
    def test_missing_asset(self):self.o.db.execute('DELETE FROM asset_identifiers');self.o.db.execute("DELETE FROM assets WHERE side='L'");self.assertIn('MISSING_ASSET',self.pair()['reasons'])
    def test_db01_projection(self):
        self.ticket()
        with Store(Path(self.tmp.name)/'agreement.sqlite',Path(os.environ['SKATE_DRAFT_MASTER_ROOT'])) as store:
            self.assertFalse(self.o.project_scope(store,T,P)['checkout_authorized']);self.o.project_scope(store,T,P);self.assertEqual(store.db.execute('SELECT count(*) FROM staging_ticket_scope').fetchone()[0],1)
            self.assertEqual(store.status(V,S,T,P)['status'],'MISSING')
    def test_no_inventory_mutation(self):self.ticket();self.pair();self.assertEqual(snapshot(self.copy),self.before)
    def test_backup_restore(self):
        self.ticket();back=Path(self.tmp.name)/'backup.sqlite';clone_fixture(self.copy,back)
        with Overlay(back) as o:self.assertEqual(o.scope(T,P),(V,S,DAY,T,P,TERMS));self.assertEqual(snapshot(back),self.before)
    def test_parallel_conflict(self):
        self.session()
        def run(p):
            with Overlay(self.copy) as o:
                try:o.ticket(T,S,[p]);return 'OK'
                except ValueError:return 'CONFLICT'
        with concurrent.futures.ThreadPoolExecutor(2) as pool:self.assertEqual(sorted(pool.map(run,[P,'DEMO-B'])),['CONFLICT','OK'])
    def test_300_pairs(self):
        big=Path(self.tmp.name)/'big.sqlite';fixture(big,300);baseline=snapshot(big);out=Path(self.tmp.name)/'big-copy.sqlite';clone_fixture(big,out)
        with Overlay(out) as o:
            o.session(S,V,DAY,TERMS,START,END)
            for i in range(300):
                o.ticket(f'DEMO-T-{i}',S,[f'DEMO-P-{i}']);self.assertEqual(o.pair(f'DEMO-SKT-{i:04}',V)['status'],'SYNTHETIC_CANDIDATE_ONLY')
            self.assertEqual(o.db.execute('SELECT count(*) FROM pos_tickets').fetchone()[0],300)
        self.assertEqual(snapshot(out),baseline)
if __name__=='__main__':unittest.main()
