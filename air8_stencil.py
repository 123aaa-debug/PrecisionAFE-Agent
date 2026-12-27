"""Generate a separate proposed stencil from the unchanged editor-produced top paste file."""
import re,json
from zipfile import ZipFile

def emit(out):
    with ZipFile(out/'gerber.zip') as z:
        src=z.read(next(k for k in z.namelist() if k.endswith('.GTP'))).decode('ascii')
    if '%FSLAX45Y45*%' not in src or '%MOMM*%' not in src:raise ValueError('Unexpected paste format')
    b=json.loads((out/'design.json').read_text('utf8'))['board']
    n=max(int(x) for x in re.findall('%ADD(\\d+)',src))
    data={}
    for ref,size,count,side,step in [('U1',6.8,4,1.30,1.6),('U32',6.,3,1.60,1.9)]:
        n+=1
        old=re.findall(r'%ADD(\d+)R,'+re.escape(str(size)+'X'+str(size))+'\\*%',src)
        if len(old)!=1:raise ValueError('Unexpected center pad aperture '+ref)
        code=old[0]
        pat=r'G54D'+code+r'\*\s*G01X(\d+)Y(\d+)D03\*'
        match=re.findall(pat,src)
        if len(match)!=1:raise ValueError('Unrecognized center pad flash '+ref)
        cx,cy=map(int,match[0])
        if any(abs(a-bb/1e5)>.001 for a,bb in zip(b['placement_mm'][ref],[cx,cy])):raise ValueError('Wrong pad '+ref)
        text=f'G54D{n}*\r\n'
        offsets=[round((i-(count-1)/2)*step*1e5) for i in range(count)]
        for u in offsets:
            for v in offsets:text+=f'G01X{cx+u}Y{cy+v}D03*\r\n'
        src=re.sub(pat,text+'G54D'+code+'*',src)
        src=src.replace('G75*',f'%ADD{n}R,{side}X{side}*%\r\nG75*',1)
        data[ref]=dict(window_mm=side,pitch_mm=step,openings=count**2,paste_pct=round((count*side/size)**2*100,2))
    (out/'stencil-review.GTP').write_bytes(src.encode('ascii'))
    (out/'stencil-review.json').write_text(json.dumps(data,indent=2))
    return data
