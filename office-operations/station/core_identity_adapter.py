"""POS-ID01: read-only Core identity adapter for marked synthetic r03 fixtures.
No physical reader access, enrollment mutation, or checkout authorization.
"""
from contextlib import closing
from core_session_adapter import connect, check_core
from enrollment import token, uid
from identity import decode_ndef

CHANNELS = {
    'MANUAL': {'LABEL', 'MANUAL'},
    'BARCODE': {'LABEL', 'BARCODE'},
    'QR': {'LABEL', 'QR'},
    'NFC_TEXT': {'LABEL'},
    'NFC_UID': {'NFC_UID'},
}


def normalized(value, channel):
    if not isinstance(value, str) or not value.isascii() or len(value) > 256:
        raise ValueError('Invalid identifier input')
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Control character in identifier')
    result = uid(value) if channel == 'NFC_UID' else token(value)
    if not result:
        raise ValueError('Empty identifier')
    return result


def scanner_frame(raw, channel):
    """Accept one keyboard-wedge frame; strip a single terminal CR/LF or CRLF.
    The caller configures the symbology/channel; no scanner autodetection.
    """
    if channel not in ('BARCODE', 'QR') or not isinstance(raw, str):
        raise ValueError('Scanner frame requires barcode or QR channel')
    if raw.endswith('\r\n'):
        raw = raw[:-2]
    elif raw.endswith(('\r', '\n')):
        raw = raw[:-1]
    return normalized(raw, channel)


def hold(reason):
    return {'status': 'HOLD', 'reason': reason, 'checkout_authorized': False,
            'hardware_verified': False, 'mode': 'SYNTHETIC_ONLY'}


class CoreIdentity:
    def __init__(self, path):
        self.path = path

    def _lookup(self, db, channel, value):
        if channel not in CHANNELS:
            raise ValueError('Unsupported channel')
        key = normalized(value, channel)
        # Preserve actual internal IDs, never uppercase or synthesize asset IDs.
        # Build a fresh index per read transaction. This is bounded pilot code,
        # not a persistent alias store. Cross-kind collisions fail closed.
        matches = []
        for r in db.execute('SELECT identifier,asset_id,identifier_kind,active,retired_at FROM asset_identifiers'):
            k = normalized(r['identifier'], 'NFC_UID' if r['identifier_kind'] == 'NFC_UID' else 'MANUAL')
            if k == key:
                matches.append(('ASSET', r['asset_id'], r['identifier_kind'], r['active'] == 1 and r['retired_at'] is None))
        for r in db.execute('SELECT pair_id FROM skate_pairs'):
            if normalized(r['pair_id'], 'MANUAL') == key:
                matches.append(('PAIR', r['pair_id'], 'PAIR_ID', True))
        # Old aliases are conflict evidence, not an alternate enrollment database.
        for r in db.execute('SELECT label_identifier,component_id,pair_id,active,retired_at FROM label_aliases'):
            if normalized(r['label_identifier'], 'MANUAL') == key:
                current = db.execute('SELECT pair_id FROM skate_components WHERE component_id=?', (r['component_id'],)).fetchone()
                if not current or current[0] != r['pair_id']:
                    return hold('LEGACY_MEMBERSHIP_CONFLICT')
                matches.append(('ASSET', r['component_id'], 'LEGACY', r['active'] == 1 and r['retired_at'] is None))
        if not matches:
            return hold('UNKNOWN_IDENTIFIER')
        identities = {(r[0], r[1]) for r in matches}
        if len(identities) != 1:
            return hold('IDENTIFIER_COLLISION')
        if not all(r[3] for r in matches):
            return hold('RETIRED_OR_INACTIVE_IDENTIFIER')
        kinds = {r[2] for r in matches}
        typ, target = next(iter(identities))
        if typ == 'PAIR':
            # Direct canonical pair ID only; no claim of registered pair alias.
            if channel not in ('MANUAL', 'BARCODE', 'QR'):
                return hold('PAIR_CHANNEL_UNSUPPORTED')
            row = db.execute('SELECT pair_id,availability_state,maintenance_state,current_location_id,version FROM skate_pairs WHERE pair_id=?', (target,)).fetchone()
            return {'target_kind':typ,'target_id':target,'identifier_source':'CORE_PAIR_ID',
                    'observed_state':row['availability_state'],'location_id':row['current_location_id'],
                    'version':row['version'],'status':'IDENTIFIED_ONLY','checkout_authorized':False,
                    'hardware_verified':False,'mode':'SYNTHETIC_ONLY'}
        if not kinds.intersection(CHANNELS[channel]):
            return hold('CHANNEL_NOT_REGISTERED')
        r = db.execute('SELECT * FROM assets WHERE asset_id=?',(target,)).fetchone()
        if r is None:
            return hold('ASSET_MISSING')
        pair_id = None
        if r['asset_kind'] == 'SKATE_BOOT':
            c = db.execute('SELECT pair_id,side FROM skate_components WHERE component_id=?',(r['origin_component_id'],)).fetchone()
            if c is None or r['side'] != c['side'] or r['asset_id'] != r['origin_component_id']:
                return hold('COMPONENT_LINEAGE_CONFLICT')
            pair_id = c['pair_id']
        return {'target_kind':'ASSET','target_id':target,'asset_kind':r['asset_kind'],
                'current_pair_id':pair_id,'side':r['side'],'size_system':r['size_system'],
                'size_value':r['size_value'],'observed_state':r['availability_state'],
                'observed_condition':r['condition'],'location_id':r['current_location_id'],
                'version':r['version'],'identifier_source':'CORE_ASSET_IDENTIFIERS',
                'status':'IDENTIFIED_ONLY','checkout_authorized':False,'hardware_verified':False,
                'mode':'SYNTHETIC_ONLY'}

    def resolve(self, channel, value):
        with closing(connect(self.path, True)) as db:
            db.execute('BEGIN')
            try:
                check_core(db)
                return self._lookup(db, channel, value)
            finally:
                db.rollback()

    def scan(self, channel, raw):
        return self.resolve(channel, scanner_frame(raw, channel))

    def resolve_nfc(self, message, observed_uid):
        """Require both message and UID and resolve in one read snapshot."""
        text = decode_ndef(message)
        if not observed_uid:
            return hold('NFC_UID_REQUIRED')
        with closing(connect(self.path, True)) as db:
            db.execute('BEGIN')
            try:
                check_core(db)
                first = self._lookup(db, 'NFC_TEXT', text)
                second = self._lookup(db, 'NFC_UID', observed_uid)
                if first['status'] != 'IDENTIFIED_ONLY' or second['status'] != 'IDENTIFIED_ONLY':
                    return hold('NFC_READBACK_UNRESOLVED')
                if (first['target_kind'],first['target_id']) != (second['target_kind'],second['target_id']):
                    return hold('NFC_UID_TEXT_MISMATCH')
                return {**first, 'nfc_readback_matched': True}
            finally:
                db.rollback()
