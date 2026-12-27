"""Offline LCEDA primitives. forms contain no board instances, wiring, copper or routes."""
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import json, zipfile, datetime
from native_cache import _encode,_rows
from eeg import PARTS, ADS, MCU, RIGHT, LEFT, OTHER
from eeg_layout import lands
from power_domain import SYMBOLS

def uid(): return uuid4().hex[:16]
def mil(x): return round(x/.0254,4)

def symbol(forms,family,name,catalog=PARTS,symbols=SYMBOLS):
    rows=deepcopy(forms[family if family in 'RC' else 'U'])
    part=name+'.1'
    for a,b in rows:
        if a['type']=='PART': a['id']=b['title']=part
        if 'partId' in b: b['partId']=part
        if b.get('key')=='Symbol': b['value']=name
        if b.get('key')=='Designator': b['value']=family+'?'
    if family in 'RC':return rows
    ads=name==PARTS['C476817'][0]
    header=family=='J'
    left=[];right=[]
    pairs=[(i+1,230-60*(i//2)-40*(i%2)) for i in range(16)]
    pkg=next(p[2] for p in catalog.values() if p[0]==name)
    if pkg in symbols:
        labels,l,r,w,h=symbols[pkg]
        names=labels.split()
        left,right=[[(n,10*(len(seq)-1-2*i)) for i,n in enumerate(seq)] for seq in (l,r)]
    elif header:
        names=[f'{8-i//2}{"-+"[i%2]}' for i in range(16)]
        if name==PARTS['C5368737'][0]: right=pairs;w,h=25,240
        else: left=[(i+1,30-i*20) for i in range(4)];w,h=20,40;names=list('1234')
    elif ads:
        names=ADS; left=pairs;w,h=70,245
        order=RIGHT[6:14]+RIGHT[:6]+RIGHT[14:]
        right=[(n,235-10*i) for i,n in enumerate(order)]
    else:
        names=MCU;w,h=70,165
        left=[(n,155-10*i) for i,n in enumerate(LEFT)]
        right=[(n,155-10*i) for i,n in enumerate(OTHER)]
    pin=next(b for a,b in rows if a['type']=='PIN')
    attr=next(b for a,b in rows if b.get('key')=='Pin Name')
    base=[(a,b) for a,b in rows if a['type'] in ('CANVAS','PART','RECT') or
          a['type']=='ATTR' and not b['parentId']]
    for a,b in base:
        if a['type']=='RECT': b.update(dotX1=-w,dotX2=w,dotY1=-h,dotY2=h)
        if a['type']=='PART': b['BBOX']=[-w,-h,w,h]
    def add(t,b):
        i=len(base)+1
        base.append((dict(type=t,id='e'+str(i),ticket=i+2),dict(b,zIndex=i)))
        return 'e'+str(i)
    for side,seq in [(-1,left),(1,right)]:
        for n,y in seq:
            parent=add('PIN',dict(pin,x=side*(w+15),y=y,length=15,rotation=180 if side==1 else 0))
            for key,v,x,dy,d in [('Pin Name',names[n-1],w-4,-5,side),('Pin Number',str(n),w+1,0,-side),
                                ('Pin Type','Undefined',w,0,side)]:
                add('ATTR',dict(attr,parentId=parent,key=key,value=v,x=side*x,y=y+dy,fontSize=8 if key=='Pin Number' else 9,
                                align='RIGHT_BOTTOM' if d==1 else 'LEFT_BOTTOM',valueVisible=key!='Pin Type'))
    return base

def footprint(forms,pkg,title,land_fn=lands,symbols=SYMBOLS):
    body=deepcopy(forms['foot'])
    rows=[r for r in body if r[0]['type'] in ('LAYER','CANVAS','ACTIVE_LAYER')]
    def add(t,**kw):
        data=next(b for a,b in body if a['type']==t)
        idx=len(rows)+1
        rows.append((dict(type=t,id='e'+str(idx),ticket=idx),dict(data,zIndex=idx,**kw)))
    for i,(x,y,w,h,d) in enumerate(land_fn(pkg),1):
        hole=dict(holeType='ROUND',width=mil(d),height=mil(d)) if d else None
        shape=dict(padType='RECT',width=mil(w),height=mil(h),radius=0)
        if d and i!=1: shape=dict(padType='ELLIPSE',width=mil(w),height=mil(h))
        contact=(pkg=='BC2003' and i==2) or pkg=='SWD6'
        if contact:shape.update(padType='ELLIPSE')
        add('PAD',topPasteExpansion=-mil(8.9) if contact else None,bottomPasteExpansion=-mil(8.9) if contact else None,centerX=mil(x),centerY=mil(y),num=str(i),padOffsetX=0,padOffsetY=0,relativeAngle=0,
            defaultPad=shape,layerId=12 if d else 1,hole=hole)
    def line(*xy): add('POLY',path=[mil(xy[0]),mil(xy[1]),'L',*map(mil,xy[2:])])
    if pkg.endswith('64'):
        for x in [-1,1]:
            for y in [-1,1]: line(x*4.25,y*5.05,x*5.05,y*5.05,x*5.05,y*4.25)
        line(-6.2,4.44,-5.7,4.44)
    elif pkg=='USBC':
        for i,(_,b) in enumerate([r for r in rows if r[0]['type']=='PAD'][12:]):
            b['hole'].update(holeType='SLOT',width=mil(1.7 if i<2 else 1.4),height=mil(.6))
            b['padAngle']=90
            b['defaultPad'].update(padType='OVAL',width=mil(2.1 if i<2 else 1.8),height=mil(1))
    elif pkg=='FH16':
        line(-4,1.8,-4,1.25,-3.55,1.25)
    elif pkg=='LED6':
        line(-1.55,-.48,-1.55,.48)
    elif pkg=='HDMI19':
        for i,(_,b) in enumerate([r for r in rows if r[0]['type']=='PAD'][19:]):
            b['hole'].update(holeType='SLOT',width=mil(2.7 if i<2 else 1.7),height=mil(.9))
            b['padAngle']=90
            b['defaultPad'].update(padType='OVAL',width=mil(3.3 if i<2 else 2.3),height=mil(1.5))
    elif pkg=='HL100':
        line(-8.1,6.55,-6.55,6.55,-6.55,8.1)
    elif pkg=='SWD6':
        line(-6.75,1.1,-5.95,1.1)
    elif pkg in ('CLAMP','GAIN'):
        line(-1.65,-1.35,-1.65,-.80)
    elif pkg=='QN88P':
        line(-5.25,4.72,-4.72,4.72,-4.72,5.25)
    elif pkg in symbols:
        if pkg in ('SMA','SMB','SOD123FL'):
            x,y,w,h,_=next(land_fn(pkg))
            line(x-w/2-.32,-h/2,x-w/2-.32,h/2)
        elif pkg in ('PW8','RGT16','DBV5','PH3','XH2','OPA5','BUF5','ADC6','XO4','LDO5','SO8'):
            x,y,w,h,_=next(land_fn(pkg))
            line(x-.22,y+h/2+.38,x+.22,y+h/2+.38)
    elif pkg.startswith('HDR'):
        x,y=(16,1.1) if pkg=='HDR16' else (5.12,1.3)
        line(-x,-y,x,-y,x,y,-x,y,-x,-y)
        line(-x+2*y,-y,-x+2*y,y)
    else:
        y={'0402':.38,'0603':.53,'0805':.75,'1210':1.4}[pkg]
        for s in (-1,1):line(-.28,s*y,.28,s*y)
    add('ATTR',key='Footprint',value=title)
    return rows

def prepare(plan,out,catalog=PARTS,symbols=SYMBOLS,land_fn=lands,prefix="EEG"):
    with zipfile.ZipFile(Path(__file__).with_name('eeg_forms.zip')) as f: forms=json.loads(f.read('forms.json'))
    proj=plan['name']+'-'+uid()[:8]
    meta=json.loads(forms['blank.eprj3'])
    if prefix=='AIR8':meta['content']='AIR8 40 kHz / GW1NR-9 / 8TX 8RX / USB UART / HDMI-A / NEUTRON NPU'
    meta['name']=proj;meta['updated_at']=meta['created_at']=str(datetime.datetime.now())[:19]
    mapping={old:uid() for group in ['panels','boards','schematics','pcbs','sheets'] for old in meta['profile'][group]}
    root=out/'eda';root.mkdir()
    entry=root/(proj+'.eprj3')
    libs=[]; devices={};ids={}
    _,sheet=_rows(forms['sch/Schematic1/P1.esch2'],'SCH_PAGE')
    sheet.append((dict(type='CANVAS',id='CANVAS',ticket=3),dict(originX=0,originY=0,yAxisDirection='up')))
    _,board=_rows(forms['pcb/PCB1.epcb2'],'PCB')
    for a,b in list(board):
        if plan['board'].get('layers')!=4:continue
        if a['type']=='LAYER' and b['layerId']==361:
            for layer in (362,363):
                board.append((dict(a,id=f'["LAYER",{layer}]'),dict(b,layerId=layer,layerName=f'Dielectric{layer-360}')))
        if a['type']=='LAYER_PHYS' and b['zIndex']==1001:
            skin=plan['board'].get('dielectric_mm',.18)
            b['thickness']=mil(skin)
            for z,(layer,thickness) in enumerate([(15,.018),(362,1.474-2*skin),(16,.018),(363,skin)],1002):
                data=dict(b,zIndex=z,thickness=mil(thickness))
                if layer<20: data.update(material=None,permittivity=None,lossTangent=None)
                board.append((dict(a,id=f'["LAYER_PHYS",{layer}]'),data))
    forms['pcb/PCB1.epcb2']=_encode([],board)
    for i,(r,code,x,y,nets,ang) in enumerate(plan['parts'],1):
        name,brand,pkg,value=catalog[code]
        family=r[0]; fpname=prefix+'_'+pkg+'_'+family+'_'+code
        if code not in devices:
            dev,sym,fp=devices[code]=(uid(),uid(),uid())
            props={'Supplier Part':code,'Manufacturer Part':name,'Manufacturer':brand,'Supplier':'LOCAL' if code.startswith('P_') else 'LCSC',
                'Supplier Footprint':pkg,'Symbol':sym,'Footprint':fp,'Designator':family+'?','LCSC Part Name':value,
                'Name':'={Value}' if family in 'RC' else '={Manufacturer Part}','Add into BOM':'yes','Convert to PCB':'yes',
                'Description':prefix+' local library / '+pkg,'Value':value,
                'SymbolName':json.dumps(dict(name=name,uuid=sym,source='')),
                'FootprintName':json.dumps(dict(name=fpname,uuid=fp,source=''))}
            source=''
            if prefix=='AIR8':
                from air8_library import bind
                source=bind(code,pkg,props)
            for j,(key,title,rows) in enumerate([(dev,name,[]),(sym,name,symbol(forms,family,name,catalog,symbols)),(fp,fpname,footprint(forms,pkg,fpname,land_fn,symbols))]):
                head,body=deepcopy(forms['headers'][j]);body.update(uuid=key,user={})
                content=dict(title=title,tags=[],source='')
                if j==0: content.update(attributes=props,images=[],source=source)
                else: content.update(description=prefix+' local library')
                if j==1:content.update(docType=2)
                libs.extend([(head,body),(dict(type='META',ticket=2,id='META'),content),*rows])
        dev,sym,fp=devices[code]
        a,b,attrs=deepcopy(forms['inst'])
        a['id']=ids[r]=uid()
        b.update(partId=name+'.1',x=x,y=y,rotation=ang,zIndex=i)
        sheet.append((a,b))
        vals={'Symbol':sym,'Device':dev,'Unique ID':'gge'+str(i),'Designator':r}
        dx,dy={'U1':(-70,246),'U2':(-70,166),'J1':(-20,242)}.get(r,(-20,42) if family=='J' else (-10,5))
        if prefix!='EEG' and family in 'RC':dx,dy=-10,5
        if pkg in symbols:dx,dy=-symbols[pkg][3],symbols[pkg][4]+2
        for h,t in attrs:
            h['id']=uid();t['parentId']=ids[r]
            k=t['key']; t['value']=vals.get(k)
            if k in ('Designator','Name'):
                t.update(x=x+dx,y=y+dy,rotation=0,fontSize=9 if family in 'RC' else 11)
                if k=='Name':
                    if family in 'RC': t.update(value='={Value}',y=y-14)
                    else: t.update(x=x+dx+27,value='={Manufacturer Part}' if family=='U' else '1x16' if r=='J1' else '1x4')
                if pkg in symbols and k=='Name':
                    t.update(x=x+dx+(29 if prefix!='EEG' else 19),value='={Manufacturer Part}' if family=='U' else value)
                if prefix=='EEG' and family=='R' and int(r[1:])<=16 and k=='Name': t.update(x=x+6,y=y+5)
                if prefix=='EEG' and family=='R' and int(r[1:])<=16 and k=='Designator': t.update(x=x-16)
                if ang==270: t.update(x=x+8,y=y+(2 if k=='Designator' else -10))
            sheet.append((h,t))
    if prefix=='AIR8':
        from module_wires import primitives
        sheet.extend(primitives(plan['schematic_layout'],uid))
    forms['sch/Schematic1/P1.esch2']=_encode([],libs+sheet)
    forms['blank.eprj3']=json.dumps(meta,ensure_ascii=False,indent=2)
    for file,s in forms.items():
        if '.' not in file:continue
        target=entry if file.endswith('eprj3') else root/file
        target.parent.mkdir(parents=True,exist_ok=True)
        for k,v in mapping.items():s=s.replace(k,v)
        target.write_text(s,encoding='utf8',newline='\n')
    return entry,ids
