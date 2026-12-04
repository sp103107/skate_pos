"""Synthetic-only SQLite agreement staging. No Core integration or live authorization."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from agreement_registry import load_registry, review_individual, review_paper, synthetic_ref

APP_ID = 0x534B4147
VERSION = 1
DRAFT = 'REVIEW_DRAFT_NOT_APPROVED'
SCHEMA = '''
CREATE TABLE agreement_template_versions (
 template_id TEXT NOT NULL, version TEXT NOT NULL, pdf_sha256 TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state='REVIEW_DRAFT_NOT_APPROVED'), rows_per_sheet INTEGER,
 PRIMARY KEY(template_id,version), CHECK(rows_per_sheet IS NULL OR rows_per_sheet=10));
CREATE TABLE agreement_approvals (
 approval_id TEXT PRIMARY KEY, template_id TEXT NOT NULL, version TEXT NOT NULL,
 channel TEXT NOT NULL, venue_id TEXT NOT NULL, authority_ref TEXT NOT NULL,
 valid_from TEXT NOT NULL, valid_until TEXT NOT NULL,
 FOREIGN KEY(template_id,version) REFERENCES agreement_template_versions(template_id,version));
CREATE TRIGGER deny_approval BEFORE INSERT ON agreement_approvals BEGIN SELECT RAISE(ABORT,'synthetic only; approvals disabled'); END;
CREATE TABLE artifacts (sha256 TEXT PRIMARY KEY, bytes BLOB NOT NULL);
CREATE TABLE staging_ticket_scope (
 venue_id TEXT NOT NULL, session_id TEXT NOT NULL, activity_date TEXT NOT NULL,
 ticket_ref TEXT NOT NULL, participant_ref TEXT NOT NULL, terms_ref TEXT NOT NULL,
 PRIMARY KEY(venue_id,session_id,ticket_ref,participant_ref));
CREATE TABLE agreement_notice_issues (
 issue_id TEXT PRIMARY KEY, venue_id TEXT NOT NULL, session_id TEXT NOT NULL,
 activity_date TEXT NOT NULL, terms_ref TEXT NOT NULL, template_id TEXT NOT NULL CHECK(template_id='C03-N'),
 version TEXT NOT NULL, filled_sha256 TEXT NOT NULL REFERENCES artifacts(sha256),
 FOREIGN KEY(template_id,version) REFERENCES agreement_template_versions(template_id,version));
CREATE TABLE agreement_evidence (
 instance_id TEXT PRIMARY KEY, venue_id TEXT NOT NULL, session_id TEXT NOT NULL,
 ticket_ref TEXT NOT NULL, participant_ref TEXT NOT NULL, channel TEXT NOT NULL CHECK(channel IN ('INDIVIDUAL','PAPER_ROSTER')),
 template_id TEXT NOT NULL, version TEXT NOT NULL, signer_capacity TEXT NOT NULL,
 signed_at TEXT NOT NULL, artifact_sha256 TEXT NOT NULL REFERENCES artifacts(sha256),
 retained_copy_ref TEXT NOT NULL, request_sha256 TEXT NOT NULL, request_json TEXT NOT NULL,
 FOREIGN KEY(template_id,version) REFERENCES agreement_template_versions(template_id,version),
 FOREIGN KEY(venue_id,session_id,ticket_ref,participant_ref) REFERENCES staging_ticket_scope(venue_id,session_id,ticket_ref,participant_ref),
 UNIQUE(venue_id,session_id,ticket_ref,participant_ref));
CREATE TABLE agreement_roster_sheets (
 roster_id TEXT NOT NULL, sheet_number INTEGER NOT NULL CHECK(sheet_number>=1),
 issue_id TEXT NOT NULL REFERENCES agreement_notice_issues(issue_id),
 template_id TEXT NOT NULL CHECK(template_id='C03-R'), version TEXT NOT NULL,
 signed_sha256 TEXT NOT NULL REFERENCES artifacts(sha256), PRIMARY KEY(roster_id,sheet_number),
 FOREIGN KEY(template_id,version) REFERENCES agreement_template_versions(template_id,version));
CREATE TABLE agreement_roster_rows (
 roster_id TEXT NOT NULL, sheet_number INTEGER NOT NULL, row_number INTEGER NOT NULL CHECK(row_number BETWEEN 1 AND 10),
 instance_id TEXT NOT NULL UNIQUE REFERENCES agreement_evidence(instance_id),
 PRIMARY KEY(roster_id,sheet_number,row_number), FOREIGN KEY(roster_id,sheet_number) REFERENCES agreement_roster_sheets(roster_id,sheet_number));
CREATE TABLE agreement_events (
 event_id TEXT PRIMARY KEY, instance_id TEXT NOT NULL REFERENCES agreement_evidence(instance_id),
 kind TEXT NOT NULL CHECK(kind IN ('RECORDED','REVIEWED','CORRECTION_REQUESTED','REVOKED')),
 actor_ref TEXT NOT NULL, reason_ref TEXT NOT NULL, recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE VIEW agreement_status_for_ticket AS SELECT e.venue_id,e.session_id,e.ticket_ref,e.participant_ref,e.instance_id,
 CASE WHEN EXISTS(SELECT 1 FROM agreement_events v WHERE v.instance_id=e.instance_id AND v.kind='REVOKED') THEN 'REVOKED'
 WHEN EXISTS(SELECT 1 FROM agreement_events v WHERE v.instance_id=e.instance_id AND v.kind='CORRECTION_REQUESTED') THEN 'CORRECTION_REQUIRED'
 ELSE 'SYNTHETIC_REVIEW_ONLY' END AS status, 0 AS checkout_authorized FROM agreement_evidence e;
'''
TABLES = ('agreement_template_versions','agreement_approvals','artifacts','staging_ticket_scope','agreement_notice_issues','agreement_evidence','agreement_roster_sheets','agreement_roster_rows','agreement_events')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)

class Store:
    def __init__(self, path, master_root):
        self.path=Path(path).resolve(); self.root=Path(master_root).resolve()
        if self.path==self.root or self.root in self.path.parents:
            raise ValueError('Database must be outside packaged master directory')
        self.registry=load_registry(self.root)
        # Exclusive creation prevents accidental adoption of an arbitrary empty database.
        try:
            self.path.touch(mode=0o600,exist_ok=False); new=True
        except FileExistsError: new=False
        self.db=sqlite3.connect(str(self.path),timeout=10,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        try:
            self.db.execute('PRAGMA foreign_keys=ON')
            if new:
                triggers='\n'.join(f"CREATE TRIGGER immutable_{t}_{op.lower()} BEFORE {op} ON {t} BEGIN SELECT RAISE(ABORT,'immutable staging record'); END;" for t in TABLES for op in ('UPDATE','DELETE'))
                self.db.executescript('BEGIN IMMEDIATE;\n'+SCHEMA+triggers+f'\nPRAGMA application_id={APP_ID}; PRAGMA user_version={VERSION}; COMMIT;')
            if self.db.execute('PRAGMA application_id').fetchone()[0]!=APP_ID or self.db.execute('PRAGMA user_version').fetchone()[0]!=VERSION:
                raise ValueError('Not a supported agreement staging database')
            with self.transaction():
                for key,row in self.registry['templates'].items():
                    self.bind('agreement_template_versions',('template_id','version','pdf_sha256','state','rows_per_sheet'),(key,row['version'],row['pdf_sha256'],DRAFT,row.get('rows_per_sheet')),2)
        except BaseException:
            self.db.close(); raise
    def close(self): self.db.close()
    def __enter__(self): return self
    def __exit__(self,*args): self.close()
    @contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction:self.db.execute('ROLLBACK')
            raise
    def bind(self,table,columns,values,nkey):
        # Internal static table/column names only; called under a write transaction.
        old=self.db.execute(f"SELECT {','.join(columns)} FROM {table} WHERE "+' AND '.join(k+'=?' for k in columns[:nkey]),values[:nkey]).fetchone()
        if old is not None:
            if tuple(old)!=tuple(values): raise ValueError('Conflicting immutable binding: '+table)
        else:self.db.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in values)})",values)
    def stage_scope(self,venue,session,day,ticket,participant,terms):
        for x in (venue,session,ticket,participant,terms):synthetic_ref(x)
        if date.fromisoformat(day).isoformat()!=day:raise ValueError('Invalid activity date')
        with self.transaction():self.bind('staging_ticket_scope',('venue_id','session_id','ticket_ref','participant_ref','activity_date','terms_ref'),(venue,session,ticket,participant,day,terms),4)
    def artifact(self,data):
        # Synthetic marker is a guardrail, not proof of confidentiality or authenticity.
        if not isinstance(data,bytes) or not data.startswith(b'SYNTHETIC ') or len(data)>1024*1024:
            raise ValueError('Synthetic artifact bytes required (max 1 MiB)')
        key=sha(data);self.bind('artifacts',('sha256','bytes'),(key,data),1);return key
    def admit(self,channel,record,artifacts,terms_ref):
        synthetic_ref(terms_ref)
        if channel=='INDIVIDUAL':
            result=review_individual(record,self.registry,*artifacts); e=record['evidence'];signed=artifacts[1]
            template,version=e['template_id'],e['template_version']
        elif channel=='PAPER_ROSTER':
            result=review_paper(record,self.registry,*artifacts);e=record;signed=artifacts[3]
            template,version='C03-R',record['roster_version']
        else:raise ValueError('Unsupported channel')
        instance=result['instance_id']; keys=tuple(result[k] for k in ('venue_id','session_id','rental_ticket_ref','participant_ref'))
        payload=canonical({'channel':channel,'record':record,'artifact_hashes':[sha(a) for a in artifacts],'terms_ref':terms_ref}); request_sha=sha(payload.encode())
        with self.transaction():
            scope=self.db.execute('SELECT activity_date,terms_ref FROM staging_ticket_scope WHERE venue_id=? AND session_id=? AND ticket_ref=? AND participant_ref=?',keys).fetchone()
            if scope is None or tuple(scope)!=(record['activity_date'],terms_ref):raise ValueError('Unbound or mismatched staging ticket scope')
            old=self.db.execute('SELECT request_sha256 FROM agreement_evidence WHERE instance_id=?',(instance,)).fetchone()
            if old is not None:
                if old[0]!=request_sha:raise ValueError('Conflicting instance replay')
                return self._receipt(instance,True)
            signed_hash=self.artifact(signed)
            if channel=='PAPER_ROSTER':
                filled_hash=self.artifact(artifacts[2]);r=record
                self.bind('agreement_notice_issues',('issue_id','venue_id','session_id','activity_date','terms_ref','template_id','version','filled_sha256'),(r['notice_issue_id'],*keys[:2],r['activity_date'],terms_ref,'C03-N',r['notice_version'],filled_hash),1)
                self.bind('agreement_roster_sheets',('roster_id','sheet_number','issue_id','template_id','version','signed_sha256'),(r['roster_id'],r['sheet_number'],r['notice_issue_id'],'C03-R',version,signed_hash),2)
            self.db.execute('INSERT INTO agreement_evidence VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(instance,*keys,channel,template,version,e['signer_capacity'],e['signed_at_with_offset'],signed_hash,e['retained_copy_ref'],request_sha,payload))
            if channel=='PAPER_ROSTER':self.db.execute('INSERT INTO agreement_roster_rows VALUES (?,?,?,?)',(record['roster_id'],record['sheet_number'],record['row_number'],instance))
            self.db.execute('INSERT INTO agreement_events(event_id,instance_id,kind,actor_ref,reason_ref) VALUES (?,?,?,?,?)',('RECORDED:'+instance,instance,'RECORDED','DEMO-SYSTEM','DEMO-STRUCTURE'))
            return self._receipt(instance,False)
    def _receipt(self,instance,replay):
        row=self.db.execute('SELECT instance_id,status,checkout_authorized FROM agreement_status_for_ticket WHERE instance_id=?',(instance,)).fetchone()
        return {'instance_id':row[0],'status':row[1] if self._integrity(instance) else 'HOLD_ARTIFACT_INTEGRITY','checkout_authorized':False,'replay':replay,'signature_validated':False}
    def _integrity(self,instance):
        row=self.db.execute('SELECT request_json,request_sha256,artifact_sha256,channel FROM agreement_evidence WHERE instance_id=?',(instance,)).fetchone()
        if row is None or sha(row[0].encode())!=row[1]:return False
        hashes=[row[2]]
        if row[3]=='PAPER_ROSTER':
            links=self.db.execute('SELECT n.filled_sha256,s.signed_sha256 FROM agreement_roster_rows r JOIN agreement_roster_sheets s USING(roster_id,sheet_number) JOIN agreement_notice_issues n ON n.issue_id=s.issue_id WHERE r.instance_id=?',(instance,)).fetchone()
            if links is None or links[1]!=row[2]:return False
            hashes.append(links[0])
        for key in hashes:
            art=self.db.execute('SELECT bytes FROM artifacts WHERE sha256=?',(key,)).fetchone()
            if art is None or sha(art[0])!=key:return False
        return True
    def event(self,event_id,instance,kind,actor,reason):
        for x in (event_id,instance,actor,reason):synthetic_ref(x)
        if kind not in ('REVIEWED','CORRECTION_REQUESTED','REVOKED'):raise ValueError('Unsupported event')
        with self.transaction():self.bind('agreement_events',('event_id','instance_id','kind','actor_ref','reason_ref'),(event_id,instance,kind,actor,reason),1)
    def status(self,venue,session,ticket,participant):
        for x in (venue,session,ticket,participant):synthetic_ref(x)
        row=self.db.execute('SELECT instance_id,status FROM agreement_status_for_ticket WHERE venue_id=? AND session_id=? AND ticket_ref=? AND participant_ref=?',(venue,session,ticket,participant)).fetchone()
        return {'instance_id':row[0] if row else None,'status':(row[1] if self._integrity(row[0]) else 'HOLD_ARTIFACT_INTEGRITY') if row else 'MISSING','checkout_authorized':False}
    def backup(self,destination):
        dest=Path(destination).resolve()
        if dest==self.root or self.root in dest.parents:raise ValueError('Backup must be outside packaged masters')
        dest.touch(mode=0o600,exist_ok=False)
        with sqlite3.connect(str(dest)) as out:self.db.backup(out)
