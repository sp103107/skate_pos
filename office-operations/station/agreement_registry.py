"""Synthetic dual-channel evidence review. No persistence, approval, or checkout."""
import json
from datetime import datetime, date
from pathlib import Path
from signature_evidence import review, digest, ID

DRAFT='REVIEW_DRAFT_NOT_APPROVED'
COMMON={'participant_ref','venue_id','session_id','activity_date','guardian_authority_attested','mode'}
PAPER={'instance_id','signer_attribution','signer_capacity','signed_at_with_offset','rental_ticket_ref','retained_copy_ref','notice_issue_id','notice_version','roster_id','roster_version','sheet_number','row_number','notice_filled_artifact_sha256','signed_roster_sha256','staff_reference','minor_age','read_notice_attested','staff_review_attested'}

def synthetic_ref(value):
    if not isinstance(value,str) or not ID.fullmatch(value): raise ValueError('Synthetic reference required')
    return value

def load_registry(root):
    root=Path(root)
    registry=json.loads((root/'agreements.json').read_text())
    if registry.get('status')!=DRAFT or registry.get('live_signature_enabled') is not False or registry.get('approvals')!=[]: raise ValueError('Only unapproved synthetic registry permitted')
    templates=registry['templates']
    if set(templates)!={'C01','C02','C03-N','C03-R'}: raise ValueError('Unexpected agreement templates')
    for key,row in templates.items():
        name=row['pdf']
        if Path(name).name!=name or '/' in name or '\\' in name or row['status']!=DRAFT: raise ValueError('Invalid template')
        if digest((root/'documents'/name).read_bytes())!=row['pdf_sha256']: raise ValueError('Master mismatch: '+key)
    if digest((root/'documents'/'Disclaimer_Landing_Page.html').read_bytes())!=registry['digital_individual']['html_sha256']: raise ValueError('Landing page mismatch')
    if registry['paper_shared']['rows_per_sheet']!=templates['C03-R']['rows_per_sheet'] or templates['C03-R']['notice_version']!=templates['C03-N']['version']: raise ValueError('Inconsistent roster binding')
    return registry

def common(record, capacity, signer):
    if record['mode']!='SYNTHETIC_ONLY': raise ValueError('Live evidence disabled')
    for key in ('participant_ref','venue_id','session_id'): synthetic_ref(record[key])
    synthetic_ref(signer)
    day=date.fromisoformat(record['activity_date'])
    if day.isoformat()!=record['activity_date']: raise ValueError('Invalid activity date')
    guardian=capacity in ('P','G','PARENT_OR_LEGAL_GUARDIAN')
    if guardian:
        if record['guardian_authority_attested'] is not True or signer==record['participant_ref']: raise ValueError('Separate guardian attribution and authority required')
    elif capacity in ('A','ADULT_PARTICIPANT'):
        if signer!=record['participant_ref'] or record['guardian_authority_attested'] is not None: raise ValueError('Adult must sign for self')
    else: raise ValueError('Unknown signer capacity')
    return guardian

def review_individual(record, registry, rendered, signed):
    if set(record)!=COMMON|{'evidence'}: raise ValueError('Unexpected individual fields')
    evidence=record['evidence'];common(record,evidence['signer_capacity'],evidence['signer_attribution'])
    result=review(evidence,registry['templates'],rendered,signed)
    return {**result,'channel':'INDIVIDUAL','instance_id':evidence['instance_id'],'participant_ref':record['participant_ref'],'session_id':record['session_id'],'venue_id':record['venue_id'],'rental_ticket_ref':evidence['rental_ticket_ref']}

def review_paper(record,registry,notice_master,roster_master,filled_notice,signed_roster):
    if set(record)!=COMMON|PAPER: raise ValueError('Missing or unexpected roster fields')
    guardian=common(record,record['signer_capacity'],record['signer_attribution'])
    for key in ('instance_id','rental_ticket_ref','retained_copy_ref','notice_issue_id','roster_id','staff_reference'): synthetic_ref(record[key])
    age=record['minor_age']
    if guardian and (type(age) is not int or not 0<=age<18): raise ValueError('Minor age required')
    if not guardian and age is not None: raise ValueError('Adult row must not include minor age')
    notice,roster=(registry['templates'][i] for i in ('C03-N','C03-R'))
    if record['notice_version']!=notice['version'] or record['roster_version']!=roster['version'] or roster['notice_version']!=notice['version']: raise ValueError('Wrong notice or roster version')
    if type(record['row_number']) is not int or not 1<=record['row_number']<=roster['rows_per_sheet'] or type(record['sheet_number']) is not int or record['sheet_number']<1: raise ValueError('Invalid sheet or row')
    if digest(notice_master)!=notice['pdf_sha256'] or digest(roster_master)!=roster['pdf_sha256']: raise ValueError('Wrong master bytes')
    if digest(filled_notice)!=record['notice_filled_artifact_sha256'] or digest(signed_roster)!=record['signed_roster_sha256']: raise ValueError('Artifact hash mismatch')
    if filled_notice==notice_master or signed_roster==roster_master: raise ValueError('Blank master is not completed evidence')
    stamp=datetime.fromisoformat(record['signed_at_with_offset'].replace('Z','+00:00'))
    if stamp.utcoffset() is None: raise ValueError('Explicit time offset required')
    if record['read_notice_attested'] is not True or record['staff_review_attested'] is not True: raise ValueError('Required review attestations missing')
    return {'status':'SYNTHETIC_EVIDENCE_STRUCTURALLY_MATCHES','channel':'PAPER_ROSTER','instance_id':record['instance_id'],'participant_ref':record['participant_ref'],'session_id':record['session_id'],'venue_id':record['venue_id'],'rental_ticket_ref':record['rental_ticket_ref'],'roster_id':record['roster_id'],'sheet_number':record['sheet_number'],'row_number':record['row_number'],'notice_issue_id':record['notice_issue_id'],'notice_filled_artifact_sha256':record['notice_filled_artifact_sha256'],'signed_roster_sha256':record['signed_roster_sha256'],'signer_authenticated':False,'signature_validated':False,'live_record_admitted':False,'checkout_authorized':False,'legal_approval':False}

def review_batch(items,registry):
    """Validate a supplied synthetic batch atomically in memory, not a durable registry."""
    instances=set();rows=set();sheets={};notices={};participants=set();results=[]
    for channel,record,artifacts in items:
        if channel=='INDIVIDUAL': result=review_individual(record,registry,*artifacts)
        elif channel=='PAPER_ROSTER': result=review_paper(record,registry,*artifacts)
        else: raise ValueError('Unsupported channel')
        if result['instance_id'] in instances: raise ValueError('Duplicate evidence instance')
        identity=tuple(result[k] for k in ('venue_id','session_id','participant_ref','rental_ticket_ref'))
        if identity in participants: raise ValueError('Duplicate participant and ticket evidence')
        instances.add(result['instance_id']);participants.add(identity)
        if channel=='PAPER_ROSTER':
            sheet=(result['roster_id'],result['sheet_number']);row=sheet+(result['row_number'],)
            binding=tuple(result[k] for k in ('venue_id','session_id','notice_issue_id','notice_filled_artifact_sha256','signed_roster_sha256'))
            notice_binding=binding[:2]+(binding[3],)
            if row in rows or (sheet in sheets and sheets[sheet]!=binding) or (result['notice_issue_id'] in notices and notices[result['notice_issue_id']]!=notice_binding): raise ValueError('Duplicate row or inconsistent sheet/notice identity')
            rows.add(row);sheets[sheet]=binding;notices[result['notice_issue_id']]=notice_binding
        results.append(result)
    return results
