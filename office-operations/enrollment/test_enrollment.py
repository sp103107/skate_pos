import unittest
from enrollment import plan, suggest_new_pair_ids

def pair(**changes):
    return dict(pair_id='SKT-9001',left_id='SKT-9002-L',right_id='SKT-9003-R',size='9',category='HOCKEY',**changes)

class Tests(unittest.TestCase):
    def test_preserve_repaired_boots(self):
        r=plan([pair(legacy_left='old-9',left_uid='04:11:22:33:44:55:66')],[])
        self.assertEqual(r['pairs'],1);self.assertEqual(r['labels'][1]['ndef_text'],'SKT-9002-L')
        self.assertEqual(r['labels'][1]['nfc_uid'],'04112233445566')
    def test_duplicate_batch(self):
        with self.assertRaises(ValueError):plan([pair(),pair()],[])
    def test_collision(self):
        with self.assertRaises(ValueError):plan([pair(legacy_left='OLD-9')],[dict(identifier_value='OLD-9',target_kind='ASSET',target_id='SKT-9999-R')])
    def test_existing_same(self):
        r=plan([pair()],[dict(identifier_value='SKT-9002-L',target_kind='ASSET',target_id='SKT-9002-L')]);self.assertEqual(r['aliases'][1]['status'],'EXISTING_OR_REVIEW')
    def test_missing(self):
        r=pair();r['left_id']=''
        with self.assertRaises(ValueError):plan([r],[])
    def test_wrong_side(self):
        r=pair();r['left_id']='SKT-9002-R'
        with self.assertRaises(ValueError):plan([r],[])
    def test_uid_collision(self):
        with self.assertRaises(ValueError):plan([pair(left_uid='04112233445566',right_uid='04112233445566')],[])
    def test_invalid_uid(self):
        with self.assertRaises(ValueError):plan([pair(left_uid='fake')],[])
    def test_formula_injection(self):
        with self.assertRaises(ValueError):plan([pair(legacy_left='=1+2')],[])
    def test_ambiguous_snapshot(self):
        with self.assertRaises(ValueError):plan([], [dict(identifier_value='X',target_kind='ASSET',target_id='A'),dict(identifier_value='X',target_kind='ASSET',target_id='B')])
    def test_normalized_existing_uid(self):
        with self.assertRaises(ValueError):plan([pair(left_uid='04112233445566')],[dict(identifier_value='04:11:22:33:44:55:66',identifier_kind='NFC_UID',target_kind='ASSET',target_id='SKT-9999-L')])
    def test_retired(self):
        with self.assertRaises(ValueError):plan([pair()],[dict(identifier_value='SKT-9002-L',target_kind='ASSET',target_id='SKT-9002-L',status='RETIRED')])
    def test_suggest_skips_retired_and_components(self):
        rows=[dict(target_id='SKT-0001',identifier_value='SKT-0001',status='RETIRED'),dict(target_id='SKT-0002-L',identifier_value='OLD')]
        self.assertEqual(suggest_new_pair_ids(rows,2)[0]['pair_id'],'SKT-0003')
        self.assertEqual(suggest_new_pair_ids(rows,2)[1]['right_id'],'SKT-0004-R')
    def test_suggest_exhausted(self):
        with self.assertRaises(ValueError):suggest_new_pair_ids([],2,1,1)
    def test_deduplicate_alias(self):
        r=plan([pair(legacy_left='SKT-9002-L')],[])
        self.assertEqual(len(r['aliases']),3)
if __name__=='__main__':unittest.main()
