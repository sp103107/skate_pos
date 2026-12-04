from artifact_tool import Workbook, SpreadsheetFile
from pathlib import Path
w=Workbook.create()
p=Path('/mnt/data')
N=404
def setup(name,title,note,headers,widths,last=N):
    s=w.worksheets.add(name)
    end=chr(64+len(headers))
    s.merge_cells(f'A1:{end}1');s.get_range('A1').values=[[title]]
    s.get_range(f'A1:{end}1').format={'fill':'#17354A','font':{'color':'#FFFFFF','bold':True,'size':14},'row_height':30}
    s.merge_cells(f'A2:{end}2');s.get_range('A2').values=[[note]]
    s.get_range(f'A2:{end}2').format={'fill':'#E8F1F4','wrap_text':True,'row_height':34}
    s.get_range(f'A4:{end}4').values=[headers];s.get_range(f'A4:{end}4').format={'fill':'#2C6676','font':{'bold':True,'color':'#FFFFFF'},'wrap_text':True,'row_height':29}
    for i,width in enumerate(widths,1):
        s.get_range(f'{chr(64+i)}1:{chr(64+i)}{last}').format.column_width=width
    s.get_range(f'A5:{end}{last}').format.font.color='#194E91'
    s.freeze_panes.freeze_rows(4)
    return s
d=setup('Start','SKATE POS | Enrollment staging v0.6.0','Blank working master. Enter verified IDs only; draft codes are not reservations. No live POS changes.', ['Metric / workflow','Value','Notes'],[35,19,83],20)
b=setup('Enrollment','Bulk pair enrollment','400 pair rows. Copy A:J (header row 4) to CSV for the generator. K:M are review fields, not exported.', ['pair_id','left_id','right_id','size','category','legacy_pair','legacy_left','legacy_right','left_uid','right_uid','Review','Supervisor','Paper reference'],[20,22,22,12,18,20,20,20,24,24,24,22,25])
e=setup('Existing IDs','Existing identifier snapshot','400 prepared rows; extend manually for all active AND retired aliases. Complete snapshot is required. Export A:E with headers.', ['target_kind','target_id','identifier_kind','identifier_value','status'],[20,22,22,32,21],1604)
q=setup('Label QA','Label and tag commissioning','One row per physical label/tag; use separate rows for pair card and two boots. All tests are observed results.', ['Target ID','Print batch','Barcode read','QR read','NFC read','Manual read','Attached by','Verified by','Disposition','Notes'],[23,20,19,19,19,19,21,21,23,36],1204)
b.get_range('A5:J404').set_number_format('@')
e.get_range('A5:E1604').set_number_format('@')
q.get_range('A5:B1204').set_number_format('@')
b.get_range('E5:E404').data_validation={'rule':{'type':'list','values':['HOCKEY','FIGURE','OTHER']}}
for col,values in [('A',['PAIR','ASSET']),('C',['LABEL','LEGACY','NFC_UID']),('E',['ACTIVE','RETIRED'])]:
    e.get_range(f'{col}5:{col}1604').data_validation={'rule':{'type':'list','values':values}}
for col in 'CDEF':
    q.get_range(f'{col}5:{col}1204').data_validation={'rule':{'type':'list','values':['PASS','FAIL','NOT_RUN','NOT_APPLICABLE']}}
q.get_range('I5:I1204').data_validation={'rule':{'type':'list','values':['HOLD','READY_FOR_SUPERVISOR','APPROVED']}}
# Pair staging advisory checks (actual normalized aliases validated by generator).
b.get_range('K5:K404').formulas=[[f'=IF(COUNTA(A{i}:J{i})=0,"",IF(OR(A{i}="",B{i}="",C{i}="",D{i}="",E{i}=""),"INCOMPLETE",IF(OR(B{i}=C{i},COUNTIF($A$5:$A$404,A{i})>1,COUNTIF($B$5:$C$404,B{i})>1,COUNTIF($B$5:$C$404,C{i})>1),"DUPLICATE",IF(OR(RIGHT(B{i},2)<>"-L",RIGHT(C{i},2)<>"-R"),"SIDE REVIEW","DRAFT READY"))))'] for i in range(5,N+1)]
b.get_range('K5:K404').format={'fill':'#F0F3F5','font':{'color':'#17354A'}}
d.get_range('A5:C14').values=[
['Pair rows entered',None,'Number of rows with a pair ID.'],
['Draft-ready rows',None,'Advisory checks only; generator checks normalized ID collisions.'],
['Rows requiring review',None,'Incomplete, duplicate or wrong-side entries.'],
['Draft labels',None,'One pair reference and two boot labels per draft-ready row.'],
['1 | Inventory',None,'Physically verify ownership, size, both boot labels and current pair association.'],
['2 | Existing IDs',None,'Export complete current and retired alias history from authorized records; never use empty snapshot for real fleet.'],
['3 | Generate',None,'Save Enrollment A:J and Existing IDs A:E as CSV. Run the included Python generator.'],
['4 | Verify',None,'Print at 100%, scan barcode and QR, program and read NFC, then verify manual ID.'],
['5 | Approve',None,'Supervisor resolves all discrepancies before operational use. No automatic POS import.'],
['Capacity',None,'400 pair rows, 1,600 existing alias rows and 1,200 label QA rows. Extend alias/QA sheets if needed; do not truncate snapshot.']]
d.get_range('B5:B8').formulas=[['=COUNTA(Enrollment!A5:A404)'],['=COUNTIF(Enrollment!K5:K404,"DRAFT READY")'],['=COUNTIF(Enrollment!K5:K404,"INCOMPLETE")+COUNTIF(Enrollment!K5:K404,"DUPLICATE")+COUNTIF(Enrollment!K5:K404,"SIDE REVIEW")'],['=B6*3']]
d.get_range('B5:B8').format={'fill':'#E0EEF0','font':{'bold':True,'color':'#17354A'}}
d.get_range('A9:C14').format.wrap_text=True;d.get_range('A9:C14').format.row_height=34
# save production blank before fixtures
SpreadsheetFile.export_xlsx(w).save(str(p/'Enrollment_Workbook.xlsx'))
print(w.inspect({'kind':'table','range':'Start!A5:B8','include':'values,formulas','table_max_rows':4,'table_max_cols':2}).ndjson)