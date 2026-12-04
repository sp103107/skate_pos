from artifact_tool import Workbook, SpreadsheetFile
from pathlib import Path
import sys
p=Path(sys.argv[1]) if len(sys.argv)>1 else Path.cwd()
p.mkdir(parents=True,exist_ok=True)
w=Workbook.create()
d=w.worksheets.add("Start"); s=w.worksheets.add("Commissioning")
def layout(sh,title,subtitle,headers,widths,end):
    n=len(headers); last=chr(64+n)
    sh.merge_cells(f'A1:{last}1'); sh.get_range('A1').values=[[title]]
    sh.get_range(f'A1:{last}1').format={'fill':'#17354A','font':{'bold':True,'color':'#FFFFFF','size':14},'row_height':30}
    sh.merge_cells(f'A2:{last}2');sh.get_range('A2').values=[[subtitle]]
    sh.get_range(f'A2:{last}2').format={'fill':'#E8F1F4','wrap_text':True,'row_height':32}
    sh.get_range(f'A4:{last}4').values=[headers]
    sh.get_range(f'A4:{last}4').format={'fill':'#2C6676','font':{'bold':True,'color':'#FFFFFF'},'wrap_text':True,'row_height':32}
    for i,width in enumerate(widths):
        c=chr(65+i);sh.get_range(f'{c}1:{c}{end}').format.column_width=width
    sh.freeze_panes.freeze_rows(4)
layout(d,"SKATE POS | Identifier commissioning","Staff staging only. No automatic authorization or NFC hardware connection.",["Metric / procedure","Value","Notes"],[34,18,70],16)
layout(s,"Identifier commissioning register","400 rows. Enter observed values, not assumed passes; use separate rows for each tag or label. Formula review is advisory.",["Target ID","Batch ref","NFC required?","Manual read","Barcode read","QR read","Expected UID","Observed UID","NDEF read text","Verified by","Supervisor","Disposition","Review"],[22,19,16,22,22,22,24,24,22,20,20,21,25],404)
s.get_range('A5:L404').set_number_format('@')
s.get_range('A5:L404').format.font.color='#194E91'
s.get_range('C5:C404').data_validation={'rule':{'type':'list','values':['YES','NO']}}
s.get_range('L5:L404').data_validation={'rule':{'type':'list','values':['HOLD','REVIEWED','REJECTED']}}
s.get_range('M5:M404').formulas=[[f'=IF(A{i}="","",IF(OR(B{i}="",C{i}="",D{i}="",E{i}="",F{i}="",J{i}=""),"INCOMPLETE",IF(OR(D{i}<>A{i},E{i}<>A{i},F{i}<>A{i}),"HOLD - CODE",IF(OR(C{i}="YES",G{i}<>"",H{i}<>"",I{i}<>""),IF(OR(G{i}="",H{i}="",I{i}=""),"INCOMPLETE",IF(OR(G{i}<>H{i},I{i}<>A{i}),"HOLD - NFC","REVIEW REQUIRED")),IF(C{i}="NO","REVIEW REQUIRED","INCOMPLETE")))))'] for i in range(5,405)]
s.get_range('M5:M404').format={'fill':'#EDF2F4','font':{'color':'#17354A'}}
d.get_range('A5:C13').values=[
["Entered records",None,"Number of equipment identification records entered."],
["Review required",None,"Observed text comparisons match; supervisor and software verification still required."],
["Hold - mismatch",None,"Manual, barcode, QR or NFC values disagree."],
["Incomplete",None,"Required fields missing."],
["Step 1",None,"Use the approved identifier snapshot. Do not use proposed or retired identifiers."],
["Step 2",None,"Read actual barcode, QR and manual label. Record normalized uppercase hex UID without separators."],
["Step 3",None,"For NFC capture exact NDEF message bytes using a compatible reader; verify with identity.py."],
["Step 4",None,"Supervisor reviews physical evidence and durability. This register cannot activate equipment."],
["Capacity",None,"400 prepared rows. Extend the formula and dashboard ranges together if needed."]]
d.get_range('B5:B8').formulas=[['=COUNTA(Commissioning!A5:A404)'],['=COUNTIF(Commissioning!M5:M404,"REVIEW REQUIRED")'],['=COUNTIF(Commissioning!M5:M404,"HOLD - CODE")+COUNTIF(Commissioning!M5:M404,"HOLD - NFC")'],['=COUNTIF(Commissioning!M5:M404,"INCOMPLETE")']]
d.get_range('B5:B8').format={'fill':'#DCECEF','font':{'bold':True,'color':'#17354A'}}
d.get_range('A5:C13').format.wrap_text=True;d.get_range('A5:C13').format.row_height=34
SpreadsheetFile.export_xlsx(w).save(str(p/'Commissioning_Register.xlsx'))
print(w.inspect({'kind':'table','range':'Start!A5:B8','include':'values,formulas','table_max_rows':4,'table_max_cols':2}).ndjson)
s.get_range('A5:J7').values=[['SKT-9002-L','DEMO','YES','SKT-9002-L','SKT-9002-L','SKT-9002-L','04112233445566','04112233445566','SKT-9002-L','TEST'],['SKT-9003-R','DEMO','NO','SKT-9003-R','SKT-9003-R','WRONG','','','','TEST'],['SKT-9004-L','DEMO','YES','SKT-9004-L','SKT-9004-L','SKT-9004-L','','','','TEST']]
print(w.inspect({'kind':'table','range':'Commissioning!M5:M7','include':'values,formulas','table_max_rows':3,'table_max_cols':1}).ndjson)
print(w.inspect({'kind':'table','range':'Start!B5:B8','include':'values','table_max_rows':4,'table_max_cols':1}).ndjson)
w.render({'sheet_name':'Start','range':'A1:C13','scale':1.2}).save(str(p/'commissioning_preview.png'))
