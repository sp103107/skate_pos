import tempfile, unittest
from contextlib import closing
from pathlib import Path
from core_session_adapter import connect, MARKER
from core_identity_adapter import CoreIdentity, scanner_frame
from test_core_session_adapter import fixture, snapshot, START, V
from identity import encode_ndef

L='DEMO-SKT-0000-L'; R='DEMO-SKT-0000-R'; PAIR='DEMO-SKT-0000'; UID='04112233445566'
class IdentityCoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'synthetic.sqlite';fixture(self.path);self.r=CoreIdentity(self.path)
    def tearDown(self):self.tmp.cleanup()
    def sql(self,sql,args=()):
        with closing(connect(self.path)) as db:db.execute(sql,args)
    def alias(self,value,target=L,kind='MANUAL',active=1,retired=None):
        self.sql('INSERT INTO asset_identifiers VALUES (?,?,?,?,?,?)',(value,target,kind,active,START,retired))
    def test_manual(self):self.assertEqual(self.r.resolve('MANUAL',L.lower())['target_id'],L)
    def test_barcode(self):self.assertEqual(self.r.scan('BARCODE',L+'\r\n')['target_id'],L)
    def test_qr(self):self.assertEqual(self.r.scan('QR',R+'\n')['target_id'],R)
    def test_frame_injection(self):self.assertRaises(ValueError,scanner_frame,L+'\r'+R+'\r','QR')
    def test_frame_double_suffix(self):self.assertRaises(ValueError,scanner_frame,L+'\r\r','BARCODE')
    def test_unicode(self):self.assertRaises(ValueError,self.r.resolve,'MANUAL','ſKT-0000')
    def test_bad_type(self):self.assertRaises(ValueError,self.r.resolve,'MANUAL',42)
    def test_empty(self):self.assertRaises(ValueError,self.r.resolve,'MANUAL',' ')
    def test_pair(self):
        for c in ('MANUAL','BARCODE','QR'):self.assertEqual(self.r.resolve(c,PAIR)['target_kind'],'PAIR')
    def test_pair_nfc(self):self.assertEqual(self.r.resolve('NFC_TEXT',PAIR)['reason'],'PAIR_CHANNEL_UNSUPPORTED')
    def test_unknown(self):self.assertEqual(self.r.resolve('MANUAL','9')['reason'],'UNKNOWN_IDENTIFIER')
    def test_manual_alias(self):self.alias('OLD-9');self.assertEqual(self.r.resolve('MANUAL','old-9')['target_id'],L)
    def test_manual_not_barcode(self):self.alias('OLD-9');self.assertEqual(self.r.resolve('BARCODE','OLD-9')['reason'],'CHANNEL_NOT_REGISTERED')
    def test_explicit_barcode(self):self.alias('BC-9',kind='BARCODE');self.assertEqual(self.r.scan('BARCODE','BC-9')['target_id'],L)
    def test_explicit_qr(self):self.alias('QR-9',kind='QR');self.assertEqual(self.r.scan('QR','QR-9')['target_id'],L)
    def test_retired(self):self.alias('OLD-9',active=0);self.assertEqual(self.r.resolve('MANUAL','OLD-9')['reason'],'RETIRED_OR_INACTIVE_IDENTIFIER')
    def test_retired_timestamp(self):self.alias('OLD-9',retired=START);self.assertEqual(self.r.resolve('MANUAL','OLD-9')['status'],'HOLD')
    def test_normalized_conflict(self):self.alias(L.lower(),R);self.assertEqual(self.r.resolve('MANUAL',L)['reason'],'IDENTIFIER_COLLISION')
    def test_pair_conflict(self):self.alias(PAIR);self.assertEqual(self.r.resolve('MANUAL',PAIR)['reason'],'IDENTIFIER_COLLISION')
    def test_nfc(self):self.alias(UID,kind='NFC_UID');self.assertTrue(self.r.resolve_nfc(encode_ndef(L),'04:11:22:33:44:55:66')['nfc_readback_matched'])
    def test_uid_mismatch(self):self.alias(UID,R,'NFC_UID');self.assertEqual(self.r.resolve_nfc(encode_ndef(L),UID)['reason'],'NFC_UID_TEXT_MISMATCH')
    def test_nfc_unknown(self):self.assertEqual(self.r.resolve_nfc(encode_ndef(L),UID)['reason'],'NFC_READBACK_UNRESOLVED')
    def test_nfc_missing_uid(self):self.assertEqual(self.r.resolve_nfc(encode_ndef(L),None)['reason'],'NFC_UID_REQUIRED')
    def test_nfc_bad_message(self):self.assertRaises(ValueError,self.r.resolve_nfc,b'junk',UID)
    def test_uid_normalized_collision(self):
        self.alias(UID,L,'NFC_UID');self.alias('04:11:22:33:44:55:66',R,'NFC_UID');self.assertEqual(self.r.resolve('NFC_UID',UID)['reason'],'IDENTIFIER_COLLISION')
    def test_legacy_unreconciled(self):
        self.sql('INSERT INTO label_aliases VALUES (?,?,?,?,?,?)',('OLD',L,PAIR,1,START,None));self.assertEqual(self.r.resolve('MANUAL','OLD')['reason'],'CHANNEL_NOT_REGISTERED')
    def test_legacy_retirement(self):
        self.sql('INSERT INTO label_aliases VALUES (?,?,?,?,?,?)',(L,L,PAIR,0,START,START));self.assertEqual(self.r.resolve('MANUAL',L)['reason'],'RETIRED_OR_INACTIVE_IDENTIFIER')
    def test_current_membership(self):self.assertEqual(self.r.resolve('MANUAL',L)['current_pair_id'],PAIR)
    def test_lineage_conflict(self):self.sql('UPDATE assets SET origin_component_id=NULL WHERE asset_id=?',(L,));self.assertEqual(self.r.resolve('MANUAL',L)['reason'],'COMPONENT_LINEAGE_CONFLICT')
    def test_held_is_identity_not_authority(self):
        self.sql("UPDATE assets SET availability_state='HELD' WHERE asset_id=?",(L,));r=self.r.resolve('MANUAL',L);self.assertEqual(r['observed_state'],'HELD');self.assertFalse(r['checkout_authorized'])
    def test_helmet_and_aid(self):
        for kind in ('HELMET','SKATING_AID'):
            aid='DEMO-'+kind;self.sql('INSERT INTO assets(asset_id,asset_kind,current_location_id,availability_state,created_at,updated_at) VALUES (?,?,?,?,?,?)',(aid,kind,V,'AVAILABLE',START,START));self.alias(aid,aid,'LABEL');self.assertEqual(self.r.resolve('QR',aid)['asset_kind'],kind)
    def test_opaque_target(self):
        self.sql('INSERT INTO assets(asset_id,asset_kind,current_location_id,availability_state,created_at,updated_at) VALUES (?,?,?,?,?,?)',('demo-mixedCase','HELMET',V,'AVAILABLE',START,START));self.alias('HLM-0099','demo-mixedCase','LABEL');self.assertEqual(self.r.resolve('QR','HLM-0099')['target_id'],'demo-mixedCase')
    def test_unmarked(self):self.sql('DELETE FROM runtime_meta WHERE meta_key=?',(MARKER,));self.assertRaises(ValueError,self.r.resolve,'MANUAL',L)
    def test_no_mutations(self):
        before=snapshot(self.path);self.r.resolve('MANUAL',L);self.r.scan('QR',R);self.assertEqual(snapshot(self.path),before)
    def test_no_stale_cache(self):self.alias('TEMP');self.r.resolve('MANUAL','TEMP');self.sql("UPDATE asset_identifiers SET active=0 WHERE identifier='TEMP'");self.assertEqual(self.r.resolve('MANUAL','TEMP')['status'],'HOLD')
    def test_origin_pair_is_not_current_membership(self):
        path=Path(self.tmp.name)/'two.sqlite';fixture(path,2)
        with closing(connect(path)) as db:db.execute('UPDATE assets SET origin_pair_id=? WHERE asset_id=?',('DEMO-SKT-0001',L))
        self.assertEqual(CoreIdentity(path).resolve('MANUAL',L)['current_pair_id'],PAIR)
    def test_cross_kind_collision(self):
        self.alias(UID,L,'NFC_UID');self.alias(UID.lower() if UID.lower()!=UID else ' '+UID,R,'MANUAL')
        self.assertEqual(self.r.resolve('NFC_UID',UID)['reason'],'IDENTIFIER_COLLISION')
    def test_legacy_membership_conflict(self):
        path=Path(self.tmp.name)/'legacy.sqlite';fixture(path,2)
        with closing(connect(path)) as db:db.execute('INSERT INTO label_aliases VALUES (?,?,?,?,?,?)',(L,L,'DEMO-SKT-0001',1,START,None))
        self.assertEqual(CoreIdentity(path).resolve('MANUAL',L)['reason'],'LEGACY_MEMBERSHIP_CONFLICT')
    def test_300_pair_inventory(self):
        path=Path(self.tmp.name)/'big.sqlite';fixture(path,300);r=CoreIdentity(path);before=snapshot(path)
        for i in range(300):
            pair=f'DEMO-SKT-{i:04}';self.assertEqual(r.scan('BARCODE',pair+'-L')['current_pair_id'],pair);self.assertEqual(r.scan('QR',pair+'-R')['current_pair_id'],pair)
        self.assertEqual(snapshot(path),before)
if __name__=='__main__':unittest.main()
