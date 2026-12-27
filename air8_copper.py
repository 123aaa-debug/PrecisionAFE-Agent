"""Read filled G36 boundaries, independent of the pour setup in the PCB editor."""
from zipfile import ZipFile
from pathlib import Path
import json,re

def inside(points,x,y):
    return sum((v>y)!=(b>y) and x<(a-u)*(y-v)/(b-v)+u for (u,v),(a,b) in zip(points,points[1:]))%2
def contours(raw):
    if '%FSLAX45Y45*%' not in raw or '%MOMM*%' not in raw or '%LPC' in raw:
        raise ValueError('Unexpected inner layer coordinate / polarity settings')
    for group in re.findall(r'G36\*(.*?)G37\*',raw,re.S):
        if group.count('D02')!=1 or group.count('G02')+group.count('G03'):raise ValueError('Unsupported multi-contour fill')
        pts=[(int(x)/1e5,int(y)/1e5) for x,y in re.findall(r'G01X(-?\d+)Y(-?\d+)D0[12]\*',group)]
        if len(pts)<4 or pts[0]!=pts[-1]:raise ValueError('Unclosed copper contour')
        yield pts

def verify(out):
    b=json.loads((out/'design.json').read_text('utf8'))['board']
    w,h=b['width_mm'],b['height_mm']
    stats={}
    art=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {2*w+12} {h+21}" style="background:#f6f9f9;font-family:Arial,sans-serif">']
    anchors={'GND':(8,38),'N33':(70,16),'A33':(8,35),'D33':(56,42),'V5':(14,6)}
    colors={'GND':'#196451','A33':'#146988','D33':'#48419f','N33':'#b95035','V5':'#9b6904'}
    with ZipFile(out/'gerber.zip') as z:
        for i,layer in enumerate(('Gerber_InnerLayer1.G1','Gerber_InnerLayer2.G2')):
            x=4+i*(w+4)
            art.append(f'<text x="{x}" y="6" font-size="3.4" font-weight="bold">L{i+2}   /   {layer}</text><g transform="translate({x} {h+9}) scale(1 -1)"><rect width="{w}" height="{h}" fill="#d9e3e1"/>')
            values={}
            for pts in contours(z.read(layer).decode('ascii')):
                names=[n for n,p in anchors.items() if (n=='GND')==(i==0) and inside(pts,*p)]
                if len(names)!=1 or names[0] in values:raise ValueError('Unexpected islands or merged pours '+str(names))
                n=names[0]
                area=abs(sum(u*b-a*v for (u,v),(a,b) in zip(pts,pts[1:])))/2
                values[n]=round(area,3)
                path=' '.join(f'{u:.4f},{v:.4f}' for u,v in pts)
                art.append(f'<polygon fill="{colors[n]}" fill-rule="evenodd" points="{path}"/>')
            if set(values)!=({ 'GND' } if not i else {'N33','A33','V5','D33'}):raise ValueError('Missing inner layer fill')
            art.append('</g>')
            pct=sum(values.values())*100/(w*h)
            if pct<(85 if i==0 else 75):raise ValueError('Insufficient copper coverage')
            stats[layer]=dict(region_area_mm2=values,g36_pct=round(pct,2))
            for j,n in enumerate(sorted(values)):
                art.append(f'<text x="{x+18*j}" y="{h+14}" fill="{colors[n]}" font-size="3.2" font-weight="bold">{n}</text>')
            art.append(f'<text x="{x}" y="{h+19}" font-size="2.5">G36 regions   /   {pct:.2f}% of outline</text>')
    (out/'planes.svg').write_text(''.join(art)+'</svg>',encoding='utf8')
    (out/'copper-check.json').write_text(json.dumps(stats,indent=2))
    return stats
if __name__=='__main__':
    import sys
    print(verify(Path(sys.argv[1])))
