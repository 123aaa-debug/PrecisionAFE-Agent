"""LCEDA Pro public device identities. Align the library model to the board land datum."""
from pathlib import Path
import json
CAT=json.loads(Path(__file__).with_name("air8_catalog.json").read_text("utf8"))
def code(k):return CAT[k]['lcsc'] if k!='P_SWD' else k
def bind(k,pkg,props):
    if k=='P_SWD':
        props.update({'Add into BOM':'no','Description':'Bare SWD pogo targets. No assembled part.'})
        return ''
    c=CAT[k]
    if props['Manufacturer Part']!=c['mpn'] or not c['model'] or not c['source']:raise ValueError('Catalog mismatch '+k)
    rot={'ADC6':180,'BUF5':180,'OPA5':180,'LDO5':180,'XH2':180,'CLAMP':270,'GAIN':270,
         'SO8':270,'DCY':270,'QN88P':270,'HL100':270}.get(pkg,0)
    t=list(map(float,c['transform'].split(',')))
    for _ in range(rot//90):t[6],t[7]=-t[7],t[6]
    t[3]=(t[3]+rot)%360
    t[7]+={'FH16':1.20,'USBC':1.083,'HDMI19':1.120}.get(pkg,0)/.0254
    props.update({'Supplier Part':c['lcsc'],'Manufacturer':c['manufacturer'],'Supplier':'LCSC',
      '3D Model':c['model'],'3D Model Title':c['model_name'],'3D Model Transform':','.join(str(round(x,5)) for x in t),
      'Description':c['mpn']+' / '+c['lcsc']+' / board-specific land pattern'})
    return c['source']

