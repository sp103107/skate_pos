"""Offline enrollment proposal and label generator. No live database effects."""
import argparse
import csv
import json
import re
from pathlib import Path

FIELDS = ('pair_id','left_id','right_id','size','category','legacy_pair','legacy_left','legacy_right','left_uid','right_uid')
OUT_FIELDS = ('target_kind','target_id','identifier_kind','identifier_value','status')
PAIR = re.compile(r'SKT-[0-9]{4,8}\Z')
BOOT = re.compile(r'SKT-[0-9]{4,8}-[LR]\Z')
SAFE = re.compile(r'[A-Z0-9][A-Z0-9._:-]{0,79}\Z')

def token(value):
    value = (value or '').strip().upper()
    if value and not SAFE.fullmatch(value):
        raise ValueError('Unsupported identifier: '+value)
    return value

def uid(value):
    value = (value or '').strip().replace(':','').replace('-','').upper()
    if value and not re.fullmatch(r'(?:[0-9A-F]{8}|[0-9A-F]{14}|[0-9A-F]{20})',value):
        raise ValueError('Invalid NFC UID; record hexadecimal bytes')
    return value

def plan(rows, existing):
    """Existing is a complete supervisor-reviewed alias snapshot (not inferred)."""
    owners, retired = {}, set()
    for row in existing:
        value = uid(row['identifier_value']) if row.get('identifier_kind') == 'NFC_UID' else token(row['identifier_value'])
        kind = row['target_kind']
        target = token(row['target_id'])
        if not value or kind not in ('PAIR','ASSET') or not target:
            raise ValueError('Malformed existing alias')
        key = (kind,target)
        if value in owners and owners[value] != key:
            raise ValueError('Ambiguous existing alias: '+value)
        owners[value] = key
        if row.get('status','').strip().upper() == 'RETIRED': retired.add(value)
    proposals, items, seen = [], [], set()
    emitted = set()
    def bind(kind,target,channel,value):
        if not value: return
        key = (kind,target)
        previous = owners.get(value)
        if value in retired: raise ValueError('Retired identifier cannot be reused: '+value)
        if previous is not None and previous != key:
            raise ValueError('Identifier collision: '+value)
        owners[value] = key
        if (kind,target,value) in emitted: return
        emitted.add((kind,target,value))
        proposals.append(dict(zip(OUT_FIELDS,(kind,target,channel,value,'EXISTING_OR_REVIEW' if previous is not None else 'PROPOSED'))))
    for row in rows:
        if not any((v or '').strip() for v in row.values()): continue
        pair,left,right = (token(row.get(k)) for k in FIELDS[:3])
        if not PAIR.fullmatch(pair) or not BOOT.fullmatch(left) or not BOOT.fullmatch(right) or not left.endswith('-L') or not right.endswith('-R'):
            raise ValueError('Explicit pair and left/right permanent IDs required; preserve established boot IDs')
        if len({pair,left,right}) != 3 or seen.intersection((pair,left,right)):
            raise ValueError('Duplicate pair or boot in batch')
        if not (row.get('size') or '').strip() or not (row.get('category') or '').strip():
            raise ValueError('Size and category required')
        seen.update((pair,left,right))
        for kind,target,legacy,tag in [('PAIR',pair,'legacy_pair',None),('ASSET',left,'legacy_left','left_uid'),('ASSET',right,'legacy_right','right_uid')]:
            bind(kind,target,'LABEL',target)
            bind(kind,target,'LEGACY',token(row.get(legacy)))
            if tag: bind(kind,target,'NFC_UID',uid(row.get(tag)))
            items.append({'target_kind':kind,'target_id':target,'barcode':target,'qr':target,'ndef_text':target,'nfc_uid':uid(row.get(tag)) if tag else '', 'state':'REVIEW_REQUIRED'})
    return {'status':'PROPOSAL_ONLY','pairs':len(seen)//3,'labels':items,'aliases':proposals}

def suggest_new_pair_ids(existing, count, start=1, stop=9999):
    """Draft unused numbers only; not a reservation. Snapshot must include retired IDs."""
    if not 0 <= count <= 10000 or not 1 <= start <= stop <= 99999999:
        raise ValueError('Invalid proposed ID range or count')
    if count == 0: return []
    used = set()
    for row in existing:
        for key in ('target_id','identifier_value'):
            value = token(row.get(key))
            match = re.fullmatch(r'SKT-([0-9]{4,8})(?:-[LR])?',value)
            if match: used.add(int(match.group(1)))
    output = []
    for number in range(start,stop+1):
        if number not in used:
            pair = f'SKT-{number:04d}'
            output.append({'pair_id':pair,'left_id':pair+'-L','right_id':pair+'-R'})
            if len(output) == count: return output
    raise ValueError('Not enough unused numbers in requested range')

def read_csv(path, required):
    with open(path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if reader.fieldnames is None or not set(required).issubset(reader.fieldnames) or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError('Required unique CSV headers missing')
        rows=list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in rows):
            raise ValueError('Malformed CSV row')
        return rows

def write_labels(items,path):
    from reportlab.pdfgen import canvas
    from reportlab.graphics.barcode import code128, qr
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics import renderPDF
    c=canvas.Canvas(str(path),pagesize=(612,792))
    for i,item in enumerate(items):
        if i%12==0:
            c.setFont('Helvetica-Bold',12); c.drawString(36,760,'Equipment labels | REVIEW PROTOTYPE | print at 100%')
        n=i%12; x=36+(n%2)*270; y=730-(n//2)*115-101
        c.rect(x,y,256,101); c.setFont('Helvetica-Bold',15); c.drawString(x+9,y+80,item['target_id'])
        c.setFont('Helvetica',8); c.drawString(x+9,y+66,item['target_kind']+' | verify before application')
        bc=code128.Code128(item['barcode'],barWidth=.85,barHeight=29,quiet=True)
        if bc.width>174: raise ValueError('Identifier too long for label layout')
        bc.drawOn(c,x+3,y+22)
        q=qr.QrCodeWidget(item['qr']); b=q.getBounds(); scale=64/(b[2]-b[0]); d=Drawing(64,64,transform=[scale,0,0,scale,0,0]);d.add(q);renderPDF.draw(d,c,x+184,y+12)
        c.drawString(x+9,y+9,'NFC text: same ID | separate tag')
        if n==11: c.showPage()
    if items and len(items)%12: c.showPage()
    c.save()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('batch');p.add_argument('existing');p.add_argument('outdir');a=p.parse_args()
    result=plan(read_csv(a.batch,FIELDS),read_csv(a.existing,OUT_FIELDS));out=Path(a.outdir);out.mkdir(parents=True,exist_ok=False)
    (out/'proposal.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    for name,key,fields in [('alias_proposals.csv','aliases',OUT_FIELDS),('nfc_programming.csv','labels',('target_kind','target_id','barcode','qr','ndef_text','nfc_uid','state'))]:
        with (out/name).open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(result[key])
    if result['labels']: write_labels(result['labels'],out/'labels.pdf')
if __name__=='__main__': main()
