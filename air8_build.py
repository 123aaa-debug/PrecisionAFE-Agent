"""Use the official editor for all schematic / board operations."""
import csv,json,os

def headless():return 'false' if os.environ.get('AIR8_VISIBLE')=='1' else 'true'
from afe import cli
from eeg_build import invoke,dump,place
from eeg_library import prepare
from air8_parts import PARTS,SYMBOLS,lands
from layout import validate_layout
from air8_library import code,CAT
def native_parts(plan):
    return [[r,code(k),*rest] for r,k,*rest in plan['parts']]

def schematic(plan,out,entry,ids,session):
    sch=invoke(session,'schematic.js',out,plan=dict(input='air8',parts=native_parts(plan),schematic_layout=plan['schematic_layout'],floating=plan['floating']),
               verifyExisting=True,project=entry.stem,previewPath=(out/'schematic.png').resolve().as_posix(),cached=ids)
    warnings=[c for c in sch['unexpectedChecks'] if c['rule']=='ATTRMATCHCODE' and c['type']=='warn']
    sch['localLibraryWarnings']=warnings
    sch['unexpectedChecks']=[c for c in sch['unexpectedChecks'] if c not in warnings]
    dump(out/'eda-check.json',sch)
    if sch['unexpectedChecks']:raise ValueError(str(sch['unexpectedChecks'][:2]))
    codes={r:k for r,k,*_ in plan['parts']}
    for c in sch['netlist']['components'].values():
        p=c['props'];k=codes[p['Designator']]
        if (p['Manufacturer Part'],p['Value'])!=(PARTS[k][0],PARTS[k][3]):raise ValueError(str(p))
    print('Schematic OK',len(sch['actual']),flush=True)
    return sch


def silk(plan):
    from air8_parts import pads
    from math import dist
    b=plan['board'];w,h=b['width_mm'],b['height_mm'];pos=b['placement_mm']
    x,y,_=pos['U1']
    return [['AIR8-P',46,5.8,1.5],['40 kHz',46,3.4,1],
            ['8TX  8RX',13,4,1],['RX',4,h/2+17,1.1],['TX',26,4,1.1],
            ['J17     1V8',x,h-4.8,.78],['5V   G',w-11,h-7.3,.85],['NPU',w-15,28.4,1],['SWD',w-3,25.5,.8],['J22',w-3,8.5,.8],
            ['USB',w-4,h-27,.9],['HDMI',w-6,y+6.5,.88],['U1',x-6,y+8,.8],
            ['J19',w-16,h-5,.8],['3V3',w-4,h-30,.74],['CLK',x,y-19,.9]]

def legend(plan,routes):
    from air8_parts import pads
    b=plan['board'];w,h=b['width_mm'],b['height_mm']
    obstacles=[(x,y,u/2+.22,v/2+.22) for n,x,y,u,v,d in pads(plan).values()]
    obstacles.extend((x,y,.31,.31) for n,x,y in routes['vias'])
    obstacles.extend((x,y,2.8,2.8) for x,y in b['mounting_holes_mm'])
    result=[]
    for text,x,y,size in silk(plan):
        dx,dy=len(text)*size*.45+.35,.67*size+.22
        for off in [0,.35,-.35,.7,-.7,1.2,-1.2,1.8,-1.8,2.5,-2.5]:
            if not dy+.3<y+off<h-dy-.3 or not dx+.3<x<w-dx-.3:continue
            if all(abs(x-u)>dx+a or abs(y+off-v)>dy+c for u,v,a,c in obstacles):
                result.append([text,x,y+off,size]);obstacles.append((x,y+off,dx,dy));break
    return result

def generate(plan,out,without_eda,audit):
    from air8_route import route
    validate_layout(plan)
    for k in ('power','adc','spec'):dump(out/(k+'.json'),plan[k])
    routes=route(plan)
    dump(out/'routing.json',routes)
    with (out/'bom.csv').open('w',encoding='utf-8-sig',newline='') as f:
        rows=csv.writer(f);rows.writerow(['Ref','Library ID','MPN','Manufacturer','Package','Value'])
        for r,k,*_ in plan['parts']:rows.writerow([r,code(k),*PARTS[k]]) if k!='P_SWD' else None
    if without_eda:
        from air8_report import report
        report(plan,out)
        return True
    entry,ids=prepare(plan,out,PARTS,SYMBOLS,lands,'AIR8')
    return populate(plan,out,entry,ids,routes,audit)

def populate(plan,out,entry,ids,routes,audit):
    session=cli('open','--path',str(entry.resolve()),'--headless',headless())['sessionId']
    try:
        sch=schematic(plan,out,entry,ids,session)
        pcb=place(session,plan,out,sch,routes,legend(plan,routes))
    finally:cli('session','close','--session',session,'--destroy')
    return verify(plan,out,entry,sch,pcb,audit)


def verify(plan,out,entry,sch,pcb,audit):
    from sensor_build import _prepare_pcb
    import packing,process_audit
    from zipfile import ZipFile
    from math import dist
    from air8_parts import pads,VIDEO
    import re
    b=plan['board']
    if not pcb['passed'] or not all(pcb['exported'].values()):raise ValueError('PCB export failed')
    pos={c['reference']:[c['xMm'],c['yMm'],c['angle']] for c in pcb['placementReadback']}
    validate_layout(dict(plan,board=dict(b,placement_mm=pos)))
    dump(out/'packing-check.json',packing.readback(plan,pcb))
    _prepare_pcb(out,next(out.glob('eda/pcb/*.epcb2')))
    session=cli('open','--path',str(entry.resolve()),'--headless',headless())['sessionId']
    try:
        again=invoke(session,'reopen.js',out,expected=sch['actual'],placement=b['placement_mm'],
            parts={r:code(k) for r,k,*_ in plan['parts']},floating=plan['floating'],localLibrary=True,
            preview=(out/'pcb-reopen.png').resolve().as_posix())
        dump(out/'reopen-check.json',again)
        if not again['passed']:raise ValueError('Reopen checks failed')
    finally:cli('session','close','--session',session,'--destroy')
    for ext in ('esch2','epcb2'):
        fmt=cli('format','validate','--file',str(next(out.glob(f'eda/**/*.{ext}')).resolve()))
        dump(out/(ext+'-check.json'),fmt)
        if not fmt['ok']:raise ValueError('Strict format '+ext)
    return finish(plan,out,entry,sch,pcb,audit)

def finish(plan,out,entry,sch,pcb,audit):
    import process_audit,re
    from zipfile import ZipFile
    from math import dist
    from air8_parts import pads,VIDEO
    loc=pads(plan)
    slots=[loc['J18.'+str(i)][1:] for i in range(20,24)]+[loc['J21.'+str(i)][1:] for i in range(13,17)]
    with ZipFile(out/'gerber.zip') as z:
        raw=z.read('Drill_PTH_Through.DRL').decode('ascii')
    got=[]
    for x,y,u,v in re.findall(r'X([-\d.]+)Y([-\d.]+)G85X([-\d.]+)Y([-\d.]+)',raw):
        x,y,u,v=map(float,(x,y,u,v))
        got.append([(x+u)/2,(y+v)/2,abs(x-u),abs(y-v)])
    dump(out/'slots.json',got)
    if len(got)!=8 or any(min(dist(p,[x,y,w-h,0]) for p in got)>.001 for x,y,w,h,d in slots):
        raise ValueError('HDMI or USB slot travel or orientation '+str(got))
    digital=[f'{n}{i}' for n in ('TX','SD') for i in range(8)]+['SCLK0','SCLK1','CSN0','CSN1','V5','V12','D33','N33','AI_CLK','AI_CS','AI_MOSI','AI_MISO']
    b=dict(plan['board'],air_array=True,special_drills=[[x,y,d] for x,y,w,h,d in slots],
        keepaway_mm=[(n+str(i),digital,6) for n in ('RX','BP','LIM') for i in range(8)])
    cam=audit(out,b)
    dump(out/'manufacturing-check.json',cam)
    proc=process_audit.audit(out,dict(plan,board=b))
    dump(out/'process-check.json',proc)
    if not proc['passed']:raise ValueError(str([g for g in proc['gates'] if g['margin']<0])+str(proc.get('error')))
    native=process_audit._native(out)
    lengths={n:pcb['analogLengths'][n]*.0254 for n in plan['board']['priority_nets']}
    critical={n for n in lengths if n.startswith(('RX','BP','LIM','HG','LG','FB','VO','IN','DRV','OUT'))}|set(VIDEO)|{'F'+n for n in VIDEO}
    if any(x['netName'] in critical for x in native['VIA']) or any(x['netName'] in critical and x['layerId']!=1 for x in native['LINE']):
        raise ValueError('Analog/video layer change')
    lanes={n:lengths[n]+lengths['F'+n] for n in VIDEO}
    skew={n[:-1]:abs(v-lanes[n[:-1]+'N']) for n,v in lanes.items() if n.endswith('P')}
    if max(skew.values())>.45:raise ValueError('Video intra-pair skew')
    dump(out/'layout-check.json',dict(passed=True,critical_top=sorted(critical),lengths_mm=lengths,lanes_mm=lanes,skew_mm=skew))
    from air8_report import report
    report(plan,out,entry)
    return True

