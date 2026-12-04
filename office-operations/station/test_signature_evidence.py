import unittest
from signature_evidence import review,digest
class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rendered=b'SYNTHETIC AGREEMENT';self.signed=b'SYNTHETIC EVIDENCE BYTES -- NOT A SIGNATURE'
        self.templates={'C01':dict(status='REVIEW_DRAFT_NOT_APPROVED',version='0.3.0-draft',pdf_sha256=digest(self.rendered)), 'C02':dict(status='REVIEW_DRAFT_NOT_APPROVED',version='0.3.0-draft',pdf_sha256=digest(self.rendered))}
        self.record=dict(instance_id='DEMO-I1',template_id='C01',template_version='0.3.0-draft',rendered_sha256=digest(self.rendered),signed_artifact_sha256=digest(self.signed),signer_attribution='DEMO-SIGNER',signer_capacity='ADULT_PARTICIPANT',signed_at_with_offset='2026-12-03T10:00:00-05:00',source_channel='PAPER_SCAN',retained_copy_ref='DEMO-COPY',consent_to_electronic_process_if_applicable=None,rental_ticket_ref='DEMO-TICKET',mode='SYNTHETIC_ONLY')
    def run_case(self,**changes): return review({**self.record,**changes},self.templates,self.rendered,self.signed)
    def test_paper(self): self.assertFalse(self.run_case()['checkout_authorized'])
    def test_guardian(self): self.assertEqual(self.run_case(template_id='C02',signer_capacity='PARENT_OR_LEGAL_GUARDIAN')['template_id'],'C02')
    def test_electronic(self): self.assertFalse(self.run_case(source_channel='ELECTRONIC',consent_to_electronic_process_if_applicable=True)['signature_validated'])
    def test_live_rejected(self):
        with self.assertRaises(ValueError): self.run_case(mode='LIVE')
    def test_extra_fields(self):
        with self.assertRaises(ValueError): self.run_case(participant_name='Example')
    def test_wrong_capacity(self):
        with self.assertRaises(ValueError): self.run_case(template_id='C02')
    def test_no_offset(self):
        with self.assertRaises(ValueError): self.run_case(signed_at_with_offset='2026-12-03T10:00:00')
    def test_wrong_version(self):
        with self.assertRaises(ValueError): self.run_case(template_version='9.0')
    def test_wrong_digest(self):
        with self.assertRaises(ValueError): self.run_case(signed_artifact_sha256='a'*64)
    def test_bad_render(self):
        with self.assertRaises(ValueError): review(self.record,self.templates,b'changed',self.signed)
    def test_no_electronic_consent(self):
        with self.assertRaises(ValueError): self.run_case(source_channel='ELECTRONIC')
    def test_paper_consent_mismatch(self):
        with self.assertRaises(ValueError): self.run_case(consent_to_electronic_process_if_applicable=True)
    def test_unsigned_template(self):
        with self.assertRaises(ValueError): review({**self.record,'signed_artifact_sha256':digest(self.rendered)},self.templates,self.rendered,self.rendered)
    def test_real_ref(self):
        with self.assertRaises(ValueError): self.run_case(signer_attribution='REAL-USER')
if __name__=='__main__': unittest.main()
