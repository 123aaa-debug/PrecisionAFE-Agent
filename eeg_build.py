"""Native offline generation and independent acceptance for the EEG topology."""
from pathlib import Path
import json,csv
from afe import cli
from eeg_library import prepare
from verification import reopen, paste_via_review
from zipfile import ZipFile
from eeg_layout import measure
from layout import validate_layout

def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')

def invoke(session,script,folder,**params):
    source=Path(__file__).with_name(script).read_text('utf8')
    js=folder/('invoke-'+script)
    js.write_text('const inputArgs='+json.dumps(params,ensure_ascii=False)+';\n'+source.replace('__CLI__.args','inputArgs'),encoding='utf8')
    try:
        return cli('invoke','--session',session,'--code-file',str(js.resolve()),'--timeout','300000',timeout=320)
    finally: js.unlink()

def generate(plan,out,without_eda,audit):
    validate_layout(plan)
    if plan.get('power'):dump(out/'power.json',plan['power'])
    if 'adc' in plan:dump(out/'adc-config.json',plan['adc'])
    dump(out/'spec.json',dict(plan['spec'],topology=plan['input']))
    if without_eda:
        from eeg_report import model_only
        model_only(plan,out)
        return True
    entry,ids=prepare(plan,out)
    session=cli('open','--path',str(entry.resolve()),'--headless','true')['sessionId']
    try:
        sch=invoke(session,'schematic.js',out,plan={k:plan[k] for k in ('input','parts', 'schematic_layout','floating','power') if k in plan},
                   project=entry.stem,previewPath=(out/'schematic.png').resolve().as_posix(),cached=ids)
        check_library(plan,sch)
        dump(out/'eda-check.json',sch)
        if sch['unexpectedChecks']:raise ValueError('Unexpected schematic checks')
        print('Schematic verified',flush=True)
        pcb=draw(session,plan,out,sch)
    finally: cli('session','close','--session',session,'--destroy')
    return verify(plan,out,entry,sch,pcb,audit)

def draw(session,plan,out,sch):
    if plan['input']=='coin_ntc':
        from coin_ntc import artwork
        return place(session,plan,out,sch,*artwork(plan))
    from eeg_route import route
    routes=route(plan)
    routes['planes']=[('GND',15,.5,55.5),('AV5',16,19,28.75),('D3V3',16,29.25,55.5)]
    silk=[['EEG  08',17,36.7,1.7],['DIFFERENTIAL',17,34.45,.82],['SIM ONLY',17,4.2,1.1],
          ['REV A',17,2.5,.85],['U1',19.25,27.3,.85],['U2',51.1,13,.85],
          ['J2',23.5,37,.85],['J3',37.1,37,.85],['J4',37.1,3,.85]]
    for i in range(16):silk.append([str(8-i//2)+'-+'[i%2],4.9,35-2*i,.87])
    for x,y,names in [(30,34.9,['5V','G','G','3V3']),(44,34.25,['TX','RX','G','RST']),(44,5.35,['IO','CK','G','VT'])]:
        for i,n in enumerate(names):silk.append([n,x+2.54*(i-1.5),y,.8])
    if plan.get("power"):
        routes['planes']=plan['board']['planes']
        usb=plan['power']['port']=='usb_c'
        b=plan['board']
        pos=b['placement_mm']
        w,h=b['width_mm'],b['height_mm']
        pack=pos['J5'][1]
        silk=[['EEG 08',26,h-1.55,1.15],['SIM ONLY',21.6,2.6,1],['REV C',32,2,.85],
              ['U1',19.3,h/2+7.1,.85],['U2',51.6,h/2-6.8,.8],
              ['J3',37,h-2.8,.85],['J4',37,3,.85],
              ['J5  1S',w-3.4,pack+4.85,.86],
              *[[t,w-1.32,pack+j,.78] for t,j in [('+',2),('T',0),('-',-2)]],
              ['U3',pos['U3'][0]+3.9,pack+2.65,.8],['U4',61,pos['U4'][1]+4.25,.8],
              ['U5',51.2,5.35,.8],['U6',54,14.2,.8],
              ['J2  5V',70.7,3.6,.84] if usb else ['J2   6V   +TIP',71,17.7,.84]]
        for i in range(16):silk.append([str(8-i//2)+'-+'[i%2],4.9,h/2+15-2*i,.82])
        for y,names in [(h-4.95,['TX','RX','G','RST']),(5.1,['IO','CK','G','VT'])]:
            for i,n in enumerate(names):silk.append([n,44+2.54*(i-1.5),y,.76])
    return place(session,plan,out,sch,routes,silk)

def place(session,plan,out,sch,routes,silk):
    dump(out/'routing.json',routes)
    dump(out/'silk.json',silk)
    pcb=invoke(session,'pcb.js',out,board=dict(plan['board'],silkscreen=silk),expected=sch['actual'],
               routes=routes,**{'out':out.resolve().as_posix()})
    dump(out/'pcb-check.json',pcb)
    print('PCB',pcb['passed'],pcb['unrouted'],str(pcb['drc'])[:300],pcb['layoutIssues'],flush=True)
    return pcb


def check_library(plan,sch):
    from eeg import PARTS
    refs={r:code for r,code,*_ in plan['parts']}
    for c in sch['netlist']['components'].values():
        p=c['props'];code=refs[p['Designator']]
        mpn,brand,pkg,val=PARTS[code]
        if (p['Supplier Part'],p['Manufacturer Part'],p['Value'])!=(code,mpn,val):
            raise ValueError('Part mismatch '+str(p))
    sch['localLibraryWarnings']=[c for c in sch['unexpectedChecks'] if c['rule']=='ATTRMATCHCODE' and c['type']=='warn']
    sch['unexpectedChecks']=[c for c in sch['unexpectedChecks'] if c not in sch['localLibraryWarnings']]

def verify(plan,out,entry,sch,pcb,audit):
    from sensor_build import _prepare_pcb
    if not pcb['passed']:raise ValueError('PCB checks failed')
    b=plan['board']
    pos={a['reference']:[a['xMm'],a['yMm'],a['angle']] for a in pcb['placementReadback']}
    validate_layout(dict(plan,board=dict(b,placement_mm=pos)))
    if plan['input']=='coin_ntc':
        import coin_ntc
        geo=coin_ntc.measure(plan,pos)
    else:geo=measure(plan,pos)
    geo.update(passed=True,readback_count=len(pos))
    dump(out/'layout-check.json',geo)
    _prepare_pcb(out,next(out.glob('eda/pcb/*.epcb2')))
    again=reopen(entry,sch['actual'],b['placement_mm'],parts={r:c for r,c,*_ in plan['parts']},
                 floating=plan['floating'],localLibrary=True,preview=(out/'pcb-reopen.png').resolve().as_posix())
    dump(out/'reopen-check.json',again)
    if not again['passed']:raise ValueError('Reopen checks failed')
    for ext in ('esch2','epcb2'):
        fmt=cli('format','validate','--file',str(next(out.glob(f'eda/**/*.{ext}')).resolve()))
        dump(out/(ext+'-check.json'),fmt)
        if not fmt['ok']:raise ValueError('Strict format '+ext)
    audit_result=audit(out,b)
    dump(out/'manufacturing-check.json',audit_result)
    if plan['input']=='coin_ntc':
        from coin_ntc import finish
    else:from eeg_report import finish
    return finish(plan,out,entry,geo,pcb,sch,audit_result)
