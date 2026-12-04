"""Optional probe using the recovered sealed Core source, not an A01 runtime test."""
import sqlite3, tempfile, uuid
from pathlib import Path
from contextlib import closing
from skate_registry.db import Database
from skate_registry.reference_data import ReferenceDataService
from skate_registry.processor import CommandProcessor
from skate_registry.events import EventLedger
from skate_registry.contracts import ContractStore
from skate_registry.util import utc_now
from core_session_adapter import Overlay, clone_fixture, connect
from test_core_session_adapter import snapshot

def main():
    with tempfile.TemporaryDirectory() as tmp:
        src=Path(tmp)/'core.sqlite'; dst=Path(tmp)/'successor.sqlite'
        d=Database(src);d.initialize(); r=ReferenceDataService(d)
        r.add_organization({'org_id':'ORG-OWNER','name':'Synthetic','org_type':'ASSET_OWNER'})
        r.add_location({'location_id':'LOC-RINK','name':'Synthetic','location_type':'RINK'})
        r.add_device({'device_id':'DEV-COUNTER','name':'Synthetic','device_type':'COUNTER_TABLET'})
        p=CommandProcessor(d)
        def command(name,payload):
            out=p.process(dict(command_id=str(uuid.uuid4()),schema_version='0.1.0',command_name=name,requested_at=utc_now(),actor_id='tester',actor_role='OWNER_ADMIN',device_id='DEV-COUNTER',location_id='LOC-RINK',idempotency_key='test:'+str(uuid.uuid4()),payload=payload,offline_created=False));assert out['status']=='ACCEPTED',out
        command('register_pair',{'pair':{'pair_id':'SKT-0001','owner_org_id':'ORG-OWNER','size_system':'US_MENS','size_value':'9','category':'HOCKEY','home_location_id':'LOC-RINK','current_location_id':'LOC-RINK','custodian_org_id':'ORG-OWNER'}})
        for side in ('L','R'):command('register_component',{'component':{'component_id':'SKT-0001-'+side,'pair_id':'SKT-0001','side':side,'label_identifier':'SKT-0001-'+side,'current_location_id':'LOC-RINK'}})
        command('link_pair',{'pair_id':'SKT-0001','left_component_id':'SKT-0001-L','right_component_id':'SKT-0001-R'})
        with closing(connect(src)) as c:
            assert EventLedger(ContractStore()).verify_chain(c)[0]
            # Install pinned A01 DDL on this temporary Core fixture only. No execution of the A01 migration.
            c.executescript((Path(__file__).parent/'fixtures/r03_assets.sql').read_text());c.execute('ALTER TABLE asset_events ADD COLUMN asset_id TEXT')
            c.execute("INSERT INTO runtime_meta(meta_key,value_json,updated_at) VALUES ('schema_level','\"r03\"',?) ON CONFLICT(meta_key) DO UPDATE SET value_json=excluded.value_json",(utc_now(),))
            c.execute("INSERT INTO runtime_meta VALUES ('pos_db02_synthetic_fixture','\"SYNTHETIC_ONLY\"',?)",(utc_now(),))
        before=snapshot(src);assert len(before['asset_events'])>=4
        clone_fixture(src,dst)
        with Overlay(dst) as o:
            assert EventLedger(ContractStore()).verify_chain(o.db)[0]
        assert snapshot(dst)==before and snapshot(src)==before
        print('PASS: real sealed Core generated',len(before['asset_events']),'historical events; chain and logical rows preserved by copy and overlay. A01 migration NOT_RUN.')
if __name__=='__main__':main()
