"""POS-DB02 synthetic Core overlay. No inventory writer, live checkout or migration of real data."""
import sqlite3
from pathlib import Path
from contextlib import contextmanager, closing
from datetime import date, datetime
from agreement_registry import synthetic_ref

MARKER = 'pos_db02_synthetic_fixture'
VERSION = 'pos-db02-overlay-1'
DDL = (
"""CREATE TABLE pos_overlay_version (version TEXT PRIMARY KEY CHECK(version='pos-db02-overlay-1'))""",
"""CREATE TABLE pos_sessions (session_id TEXT PRIMARY KEY, venue_id TEXT NOT NULL REFERENCES locations(location_id), activity_date TEXT NOT NULL, terms_ref TEXT NOT NULL, opens_at TEXT NOT NULL, closes_at TEXT NOT NULL)""",
"""CREATE TABLE pos_session_closures (session_id TEXT PRIMARY KEY REFERENCES pos_sessions(session_id), actor_ref TEXT NOT NULL, closed_at TEXT NOT NULL)""",
"""CREATE TABLE pos_tickets (ticket_ref TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES pos_sessions(session_id))""",
"""CREATE TABLE pos_ticket_participants (ticket_ref TEXT NOT NULL REFERENCES pos_tickets(ticket_ref), participant_ref TEXT NOT NULL, PRIMARY KEY(ticket_ref,participant_ref))""",
)
TABLES = ('pos_overlay_version','pos_sessions','pos_session_closures','pos_tickets','pos_ticket_participants')

def connect(path, readonly=False):
    path=Path(path).resolve()
    conn=sqlite3.connect(path.as_uri()+'?mode='+('ro' if readonly else 'rw'),uri=True,isolation_level=None,timeout=10)
    conn.row_factory=sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn

def stamp(value):
    if not isinstance(value,str) or 'T' not in value: raise ValueError('Offset timestamp required')
    dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.utcoffset() is None: raise ValueError('Offset timestamp required')
    return dt

def check_core(conn):
    meta=dict(conn.execute('SELECT meta_key,value_json FROM runtime_meta'))
    if meta.get(MARKER)!='"SYNTHETIC_ONLY"' or meta.get('schema_level')!='"r03"':
        raise ValueError('Only marked r03 synthetic fixtures permitted')
    for table,columns in {'assets':{'asset_id','asset_kind','side','size_value','size_system','condition','availability_state','current_location_id','origin_component_id','origin_pair_id','version'},'asset_identifiers':{'identifier','asset_id','active'},'skate_components':{'component_id','pair_id','side','current_location_id','component_condition','label_identifier'},'skate_pairs':{'pair_id','availability_state','maintenance_state','current_location_id','owner_org_id','custodian_org_id','size_value','size_system'},'asset_events':{'event_id','event_hash'},'locations':{'location_id','active'}}.items():
        if not columns.issubset({row[1] for row in conn.execute('PRAGMA table_info('+table+')')}):
            raise ValueError('Unexpected Core schema: '+table)
    if conn.execute('PRAGMA foreign_key_check').fetchone() is not None: raise ValueError('Core FK integrity failed')

def clone_fixture(source,destination):
    """Use SQLite backup, never mutate the source; require a synthetic fixture marker."""
    src,dest=Path(source).resolve(),Path(destination).resolve()
    if src==dest: raise ValueError('Destination must be new')
    with closing(connect(src,True)) as inp:
        check_core(inp)
        dest.touch(mode=0o600,exist_ok=False)
        try:
            with closing(connect(dest)) as out: inp.backup(out)
        except BaseException:
            dest.unlink(missing_ok=True);raise
    return dest

class Overlay:
    def __init__(self,path):
        self.path=Path(path).resolve();self.db=connect(self.path)
        try:
            check_core(self.db)
            with self.tx():
                existing={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'pos_overlay_version' in existing:
                    if not set(TABLES).issubset(existing) or [r[0] for r in self.db.execute('SELECT version FROM pos_overlay_version')]!=[VERSION]:raise ValueError('Unsupported overlay version')
                else:
                    if set(TABLES)&existing:raise ValueError('Partial overlay schema')
                    for sql in DDL:self.db.execute(sql)
                    self.db.execute('INSERT INTO pos_overlay_version VALUES (?)',(VERSION,))
                    for table in TABLES:
                        for op in ('UPDATE','DELETE'):
                            self.db.execute(f"CREATE TRIGGER {table}_{op.lower()}_guard BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'append-only overlay'); END")
        except BaseException:self.db.close();raise
    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    @contextmanager
    def tx(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:yield;self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction:self.db.execute('ROLLBACK')
            raise
    def _bind(self,table,columns,values,nkey=1):
        old=self.db.execute('SELECT '+','.join(columns)+' FROM '+table+' WHERE '+' AND '.join(c+'=?' for c in columns[:nkey]),values[:nkey]).fetchone()
        if old is not None:
            if tuple(old)!=values:raise ValueError('Conflicting replay: '+table)
            return True
        self.db.execute('INSERT INTO '+table+' ('+','.join(columns)+') VALUES ('+','.join('?' for _ in values)+')',values)
        return False
    def _session(self,session):
        r=self.db.execute('SELECT s.*,c.session_id AS closed FROM pos_sessions s LEFT JOIN pos_session_closures c USING(session_id) WHERE s.session_id=?',(session,)).fetchone()
        if r is None:raise ValueError('Unknown session')
        return r
    def session(self,session,venue,day,terms,opens,closes):
        for v in (session,venue,terms):synthetic_ref(v)
        start,end=stamp(opens),stamp(closes)
        if date.fromisoformat(day).isoformat()!=day or start.date().isoformat()!=day or end<=start:raise ValueError('Invalid session window')
        with self.tx():
            if not self.db.execute('SELECT 1 FROM locations WHERE location_id=? AND active=1',(venue,)).fetchone():raise ValueError('Unknown/inactive venue')
            return self._bind('pos_sessions',('session_id','venue_id','activity_date','terms_ref','opens_at','closes_at'),(session,venue,day,terms,opens,closes))
    def close_session(self,session,actor,when):
        for v in (session,actor):synthetic_ref(v)
        with self.tx():
            if stamp(when)<stamp(self._session(session)['opens_at']):raise ValueError('Closure before opening')
            return self._bind('pos_session_closures',('session_id','actor_ref','closed_at'),(session,actor,when))
    def ticket(self,ticket,session,participants):
        for v in (ticket,session):synthetic_ref(v)
        if not isinstance(participants,(list,tuple)) or not participants or len(set(participants))!=len(participants):raise ValueError('Unique participant roster required')
        for p in participants:synthetic_ref(p)
        with self.tx():
            old=self.db.execute('SELECT session_id FROM pos_tickets WHERE ticket_ref=?',(ticket,)).fetchone()
            if old:
                existing={r[0] for r in self.db.execute('SELECT participant_ref FROM pos_ticket_participants WHERE ticket_ref=?',(ticket,))}
                if old[0]!=session or existing!=set(participants):raise ValueError('Conflicting ticket replay')
                return True
            if self._session(session)['closed']:raise ValueError('Session closed')
            self._bind('pos_tickets',('ticket_ref','session_id'),(ticket,session))
            for p in participants:self._bind('pos_ticket_participants',('ticket_ref','participant_ref'),(ticket,p),2)
            return False
    def scope(self,ticket,participant):
        for v in (ticket,participant):synthetic_ref(v)
        row=self.db.execute('SELECT s.*,c.session_id AS closed FROM pos_ticket_participants p JOIN pos_tickets t USING(ticket_ref) JOIN pos_sessions s USING(session_id) LEFT JOIN pos_session_closures c USING(session_id) WHERE p.ticket_ref=? AND p.participant_ref=?',(ticket,participant)).fetchone()
        if row is None or row['closed']:raise ValueError('Unknown participant or closed session')
        return (row['venue_id'],row['session_id'],row['activity_date'],ticket,participant,row['terms_ref'])
    def project_scope(self,store,ticket,participant):
        # Separate staging DB, not a distributed transaction or authority grant.
        values=self.scope(ticket,participant);store.stage_scope(*values)
        return {'scope':values,'checkout_authorized':False,'mode':'SYNTHETIC_ONLY'}
    def pair(self,pair_id,venue):
        for v in (pair_id,venue):synthetic_ref(v)
        self.db.execute('BEGIN')
        try:
            pair=self.db.execute('SELECT * FROM skate_pairs WHERE pair_id=?',(pair_id,)).fetchone()
            if pair is None:raise ValueError('Unknown pair')
            rows=self.db.execute('''SELECT c.component_id,c.side AS component_side,c.current_location_id AS component_location,c.component_condition,c.label_identifier,a.asset_id,a.side,a.asset_kind,a.size_system,a.size_value,a.condition,a.availability_state,a.current_location_id,a.origin_component_id,a.origin_pair_id,a.version,i.asset_id AS label_asset,i.active AS label_active FROM skate_components c LEFT JOIN assets a ON a.asset_id=c.component_id LEFT JOIN asset_identifiers i ON i.identifier=c.label_identifier WHERE c.pair_id=? ORDER BY c.side''',(pair_id,)).fetchall()
            reasons=[]
            if pair['availability_state']!='AVAILABLE':reasons.append('PAIR_NOT_AVAILABLE')
            if pair['maintenance_state']!='OK' or pair['lifecycle_state']!='ACTIVE' or pair['maintenance_flags_json']!='[]':reasons.append('PAIR_MAINTENANCE_OR_LIFECYCLE_HOLD')
            if pair['current_location_id']!=venue:reasons.append('PAIR_WRONG_VENUE')
            if len(rows)!=2 or [r['component_side'] for r in rows]!=['L','R']:reasons.append('INCOMPLETE_PAIR')
            for r in rows:
                if r['asset_id'] is None:reasons.append('MISSING_ASSET');continue
                if r['asset_kind']!='SKATE_BOOT' or r['side']!=r['component_side'] or r['origin_component_id']!=r['component_id']:reasons.append('LINEAGE_OR_SIDE_CONFLICT')
                if (r['size_system'],r['size_value'])!=(pair['size_system'],pair['size_value']):reasons.append('SIZE_CONFLICT')
                if r['current_location_id']!=venue or r['component_location']!=venue:reasons.append('BOOT_WRONG_VENUE')
                if r['availability_state']!='AVAILABLE' or r['condition']!='GOOD' or r['component_condition']!='GOOD':reasons.append('BOOT_NOT_AVAILABLE_OR_GOOD')
                if r['label_asset']!=r['asset_id'] or r['label_active']!=1:reasons.append('LABEL_CONFLICT')
            return {'pair_id':pair_id,'asset_ids':[r['asset_id'] for r in rows if r['asset_id']], 'owner_org_id':pair['owner_org_id'],'custodian_org_id':pair['custodian_org_id'],'status':'HOLD' if reasons else 'SYNTHETIC_CANDIDATE_ONLY','reasons':sorted(set(reasons)),'checkout_authorized':False}
        finally:self.db.execute('ROLLBACK')
