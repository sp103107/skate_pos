import unittest
from identity import encode_ndef,decode_ndef,Resolver,commission

ID='SKT-9002-L'; OTHER='SKT-9003-R'; UID='04112233445566'
def row(value, target=ID, kind='LABEL', status='ACTIVE', typ='ASSET'):
    return dict(identifier_value=value,target_id=target,identifier_kind=kind,status=status,target_kind=typ)
class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.r=Resolver([row(ID),row(OTHER,OTHER),row('OLD-09',kind='LEGACY'),row(UID,kind='NFC_UID'),row('AABBCCDD',OTHER,'NFC_UID'),row('OLD-01',kind='LEGACY',status='RETIRED')])
        self.obs=dict(manual=ID,barcode=ID,qr=ID,ndef_hex=encode_ndef(ID).hex(),uid=UID)
    def test_golden_ndef(self):
        self.assertEqual(encode_ndef('SKT-0001'),bytes.fromhex('D1010B5402656E534B542D30303031'))
    def test_roundtrip(self): self.assertEqual(decode_ndef(encode_ndef(ID)),ID)
    def test_lowercase_encoding(self): self.assertEqual(encode_ndef(ID.lower()),encode_ndef(ID))
    def test_truncated(self):
        with self.assertRaises(ValueError): decode_ndef(encode_ndef(ID)[:-1])
    def test_trailing(self):
        with self.assertRaises(ValueError): decode_ndef(encode_ndef(ID)+b'\x00')
    def test_noncanonical(self):
        with self.assertRaises(ValueError): decode_ndef(encode_ndef(ID).replace(b'SKT',b'skt'))
    def test_identical_channels(self):
        for c in ('MANUAL','BARCODE','QR','NFC_TEXT'): self.assertEqual(self.r.resolve(c,ID)['target_id'],ID)
    def test_uid_normalization(self): self.assertEqual(self.r.resolve('NFC_UID','04:11:22:33:44:55:66')['target_id'],ID)
    def test_legacy(self): self.assertEqual(self.r.resolve('MANUAL','old-09')['target_id'],ID)
    def test_legacy_not_barcode(self):
        with self.assertRaises(ValueError): self.r.resolve('BARCODE','OLD-09')
    def test_unknown(self):
        with self.assertRaises(ValueError): self.r.resolve('MANUAL','9')
    def test_retired(self):
        with self.assertRaises(ValueError): self.r.resolve('MANUAL','OLD-01')
    def test_uid_mismatch(self):
        with self.assertRaises(ValueError): self.r.resolve_nfc(encode_ndef(ID),'AABBCCDD')
    def test_unknown_uid(self):
        with self.assertRaises(ValueError): self.r.resolve_nfc(encode_ndef(ID),'11223344')
    def test_conflict(self):
        with self.assertRaises(ValueError): Resolver([row(ID),row(ID,OTHER)])
    def test_retired_conflict(self):
        with self.assertRaises(ValueError): Resolver([row(ID),row(ID,status='RETIRED')])
    def test_proposal_not_active(self):
        with self.assertRaises(ValueError): Resolver([row(ID,status='PROPOSED')])
    def test_commission(self):
        result=commission(self.r,ID,self.obs,True)
        self.assertEqual(result['status'],'READY_FOR_SUPERVISOR_REVIEW');self.assertFalse(result['checkout_authorized'])
    def test_commission_wrong_qr(self): self.assertEqual(commission(self.r,ID,{**self.obs,'qr':OTHER},True)['status'],'HOLD')
    def test_missing_nfc(self): self.assertEqual(commission(self.r,ID,{**self.obs,'uid':''},True)['status'],'HOLD')
    def test_no_nfc_profile(self): self.assertEqual(commission(self.r,ID,dict(manual=ID,barcode=ID,qr=ID),False)['status'],'READY_FOR_SUPERVISOR_REVIEW')
    def test_partial_optional_nfc(self): self.assertEqual(commission(self.r,ID,dict(manual=ID,barcode=ID,qr=ID,uid=UID),False)['status'],'HOLD')
    def test_malformed_observation(self):
        with self.assertRaises(ValueError): commission(self.r,ID,[],True)
    def test_injection(self):
        with self.assertRaises(ValueError): encode_ndef('=1+1')
if __name__=='__main__': unittest.main()
