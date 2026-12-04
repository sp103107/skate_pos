"""Review synthetic agreement evidence only. No signature capture or legal approval."""
import hashlib
import re
from datetime import datetime

REQUIRED = {'instance_id', 'template_id', 'template_version', 'rendered_sha256',
            'signed_artifact_sha256', 'signer_attribution', 'signer_capacity',
            'signed_at_with_offset', 'source_channel', 'retained_copy_ref',
            'consent_to_electronic_process_if_applicable', 'rental_ticket_ref', 'mode'}
HEX = re.compile(r'[0-9a-f]{64}\Z')
ID = re.compile(r'DEMO-[A-Z0-9][A-Z0-9_-]{0,79}\Z')

def digest(data):
    if not isinstance(data, bytes) or not data:
        raise ValueError('Nonempty artifact bytes required')
    return hashlib.sha256(data).hexdigest()

def review(record, agreements, rendered, signed):
    """Validate exact bytes against a draft template and synthetic evidence record.

    A matching hash proves byte identity only; it does not authenticate a signer.
    No persistence, live record admission, electronic consent or release is granted.
    """
    if not isinstance(record, dict) or set(record) != REQUIRED:
        raise ValueError('Evidence record has missing or unexpected fields')
    if record['mode'] != 'SYNTHETIC_ONLY':
        raise ValueError('Real signature evidence is disabled')
    for key in ('instance_id','signer_attribution','retained_copy_ref','rental_ticket_ref'):
        if not isinstance(record[key], str) or not ID.fullmatch(record[key]):
            raise ValueError('Synthetic references required: '+key)
    template = agreements.get(record['template_id'])
    if not template or record['template_id'] not in ('C01','C02'):
        raise ValueError('Unknown template')
    if template.get('status') != 'REVIEW_DRAFT_NOT_APPROVED' or record['template_version'] != template.get('version'):
        raise ValueError('Wrong draft version or template state')
    expected = 'ADULT_PARTICIPANT' if record['template_id']=='C01' else 'PARENT_OR_LEGAL_GUARDIAN'
    if record['signer_capacity'] != expected:
        raise ValueError('Signer capacity does not match template')
    for key in ('rendered_sha256','signed_artifact_sha256'):
        if not isinstance(record[key], str) or not HEX.fullmatch(record[key]):
            raise ValueError('Invalid SHA-256: '+key)
    if digest(rendered) != record['rendered_sha256'] or record['rendered_sha256'] != template.get('pdf_sha256'):
        raise ValueError('Rendered agreement bytes differ from controlled template')
    if digest(signed) != record['signed_artifact_sha256']:
        raise ValueError('Signed artifact bytes differ from evidence record')
    if rendered == signed:
        raise ValueError('Unsigned template is not signed evidence')
    stamp=record['signed_at_with_offset']
    if not isinstance(stamp,str) or not re.search(r'(?:Z|[+-]\d{2}:\d{2})$',stamp) or 'T' not in stamp:
        raise ValueError('Timestamp requires explicit UTC offset')
    try:
        dt=datetime.fromisoformat(stamp.replace('Z','+00:00'))
    except ValueError as exc:
        raise ValueError('Invalid timestamp') from exc
    if dt.utcoffset() is None:
        raise ValueError('Timestamp requires explicit UTC offset')
    channel=record['source_channel']; consent=record['consent_to_electronic_process_if_applicable']
    if channel not in ('PAPER_SCAN','ELECTRONIC'):
        raise ValueError('Unsupported evidence channel')
    if channel=='ELECTRONIC' and consent is not True:
        raise ValueError('Electronic consent not recorded')
    if channel=='PAPER_SCAN' and consent is not None:
        raise ValueError('Paper evidence must use null electronic consent')
    return {'status':'SYNTHETIC_EVIDENCE_STRUCTURALLY_MATCHES',
            'template_id':record['template_id'],'template_version':record['template_version'],
            'signer_authenticated':False,'signature_validated':False,'live_record_admitted':False,
            'checkout_authorized':False,'legal_approval':False}
