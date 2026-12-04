"""Offline NFC text commissioning and identity resolution; never checks equipment out."""
import argparse
import json
import re
from pathlib import Path
from enrollment import token, uid, read_csv, OUT_FIELDS

CHANNELS = {'MANUAL': {'LABEL', 'LEGACY'}, 'BARCODE': {'LABEL'},
            'QR': {'LABEL'}, 'NFC_TEXT': {'LABEL'}, 'NFC_UID': {'NFC_UID'}}


def encode_ndef(identifier):
    """One UTF-8, English, NFC Forum well-known short Text record (message bytes)."""
    value = token(identifier)
    if not value:
        raise ValueError('Identifier required')
    payload = b'\x02en' + value.encode('ascii')
    return bytes((0xD1, 1, len(payload), 0x54)) + payload


def decode_ndef(raw):
    """Strictly accept only the single-record format produced by this module."""
    if not isinstance(raw, bytes) or len(raw) < 8 or raw[:2] != b'\xd1\x01' or raw[3:7] != b'T\x02en' or raw[2] != len(raw)-4:
        raise ValueError('Unsupported or malformed NDEF message')
    try:
        value = raw[7:].decode('ascii')
    except UnicodeDecodeError as exc:
        raise ValueError('Unsupported text') from exc
    if encode_ndef(value) != raw:
        raise ValueError('Noncanonical identifier')
    return value


class Resolver:
    """Read-only active/retired alias snapshot; not a checkout or auth service."""
    def __init__(self, rows):
        self.index = {}
        for row in rows:
            kind, state, typ = (row.get(k, '').strip().upper() for k in ('identifier_kind','status','target_kind'))
            target = token(row.get('target_id'))
            value = uid(row.get('identifier_value')) if kind == 'NFC_UID' else token(row.get('identifier_value'))
            if kind not in {'LABEL','LEGACY','NFC_UID'} or state not in {'ACTIVE','RETIRED'} or typ not in {'ASSET','PAIR'} or not target or not value:
                raise ValueError('Invalid alias snapshot row')
            previous = self.index.get(value)
            if previous is not None:
                if previous[:2] != (typ,target) or previous[2] != state:
                    raise ValueError('Conflicting alias snapshot: '+value)
                previous[3].add(kind)
            else:
                self.index[value] = (typ,target,state,{kind})

    def resolve(self, channel, value):
        if channel not in CHANNELS:
            raise ValueError('Unknown input channel')
        value = uid(value) if channel == 'NFC_UID' else token(value)
        if not value or value not in self.index:
            raise ValueError('Unknown identifier; hold for supervisor')
        typ,target,state,kinds = self.index[value]
        if state != 'ACTIVE':
            raise ValueError('Retired identifier; do not issue')
        if not kinds.intersection(CHANNELS[channel]):
            raise ValueError('Identifier not registered for this input channel')
        return {'target_kind':typ,'target_id':target,'status':'IDENTIFIED_ONLY'}

    def resolve_nfc(self, message, observed_uid=None):
        text = self.resolve('NFC_TEXT', decode_ndef(message))
        if observed_uid is not None and self.resolve('NFC_UID', observed_uid) != text:
            raise ValueError('NFC text and UID resolve to different equipment')
        return text


def commission(resolver, expected, observations, nfc_required):
    """Review raw observed values; no self-approval or claim of physical testing."""
    if not isinstance(observations, dict) or any(not isinstance(v, str) for v in observations.values()) or not isinstance(nfc_required, bool):
        raise ValueError('Observations must be an object of strings and NFC required must be boolean')
    target = resolver.resolve('BARCODE', expected)
    errors = []
    if target['target_id'] != token(expected):
        errors.append('Expected ID is not the canonical target')
    for channel,key in [('MANUAL','manual'),('BARCODE','barcode'),('QR','qr')]:
        try:
            value = observations.get(key,'')
            if token(value) != token(expected) or resolver.resolve(channel,value) != target:
                raise ValueError('Readback does not match canonical target')
        except ValueError as exc:
            errors.append(key+': '+str(exc))
    if nfc_required or observations.get('ndef_hex') or observations.get('uid'):
        try:
            hexdata = observations.get('ndef_hex','')
            taguid = observations.get('uid','')
            if not hexdata or not taguid:
                raise ValueError('Both message and UID readback required')
            if not re.fullmatch(r'(?:[0-9a-fA-F]{2})+', hexdata):
                raise ValueError('NDEF readback must be exact hex bytes')
            raw = bytes.fromhex(hexdata)
            if decode_ndef(raw) != token(expected) or resolver.resolve_nfc(raw,taguid) != target:
                raise ValueError('NFC readback mismatch')
        except ValueError as exc:
            errors.append('nfc: '+str(exc))
    return {**target,'status':'HOLD' if errors else 'READY_FOR_SUPERVISOR_REVIEW',
            'errors':errors,'physical_test_attested':False,'checkout_authorized':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('encode');a.add_argument('identifier')
    a=sub.add_parser('lookup');a.add_argument('snapshot');a.add_argument('channel',choices=CHANNELS);a.add_argument('value')
    a=sub.add_parser('verify');a.add_argument('snapshot');a.add_argument('expected');a.add_argument('observations');a.add_argument('--nfc-required',action='store_true')
    args=p.parse_args()
    try:
        if args.command=='encode':
            result={'identifier':token(args.identifier),'ndef_message_hex':encode_ndef(args.identifier).hex().upper(),'effect':'NONE'}
        else:
            resolver=Resolver(read_csv(args.snapshot,OUT_FIELDS))
            if args.command=='lookup': result=resolver.resolve(args.channel,args.value)
            else: result=commission(resolver,args.expected,json.loads(Path(args.observations).read_text()),args.nfc_required)
        print(json.dumps(result,indent=2));return 2 if result.get('status')=='HOLD' else 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'status':'HOLD','error':str(exc)}));return 2

if __name__=='__main__':
    raise SystemExit(main())
