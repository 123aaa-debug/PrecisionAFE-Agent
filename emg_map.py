"""Portable SVG inspection of placements and sensitive nets; no external dependencies."""
from html import escape
from emg_router import LANDS


def write_map(output,plan,pcb,bom):
    b=plan["board"]
    left,_,_,right,_,_,bottom,*_=b["outline_mil"]
    colors={"P":"#ffc16b","N":"#60e1df"}
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{left-12} -12 {right-left+24} {130-bottom}">',
         f'<rect x="{left}" width="{right-left}" height="{-bottom}" fill="#123d42" rx="10"/>']
    for x,y in b["mounting_holes_mm"]:
        svg.append(f'<circle fill="#eef2ef" stroke="#829d99" stroke-width="7" cx="{x/.0254}" cy="{-y/.0254}" r="63"/>')
    for net,z,x,y,u,v,w in pcb["traces"]:
        priority=net in b["priority_nets"]
        color=colors[net[-1]] if priority else "#cf9be8" if net=="RLD_BUS" else "#31565a" if z==1 else "#274b50"
        ch=net[2] if priority else ""
        svg.append(f'<path data-ch="{ch}" d="M{x} {-y} L{u} {-v}" stroke="{color}" stroke-width="{w}" stroke-linecap="round"><title>{escape(net)}</title></path>')
    for net,x,y in pcb["vias"]:
        svg.append(f'<circle cx="{x}" cy="{-y}" r="10" stroke="#79958c" stroke-width="3" fill="#0e262b"/>')
    sizes={"U7":(415,415),"U9":(415,415),"H1":(398,196),"USB2":(348,276),
           "CN2":(226,165),"U10":(400,94),"U11":(400,94),"X1":(423,175),"U2":(136,115),
           "U4":(115,100),"U3":(112,92),"U1":(104,94),"D1":(132,65)}
    for ref,(x,y,a) in pcb["placement"].items():
        code,part,val,pkg=bom[ref]
        size=sizes.get(ref,(224,440) if ref.startswith("J") else (83,47))
        w,h=size if a%180==0 else size[::-1]
        text=f"{ref}   ·   {part}   {val or ''}   ·   {code}   ·   X {x:.3f}   Y {y:.3f} mm   ·   {a:g}°"
        ch=next((str(i) for i in range(1,6) if ref in {f"J{i}",f"C{38+i}",f"R{14+2*i}",f"R{15+2*i}"}),"")
        svg.append(f'<g class="part" data-ch="{ch}" data-ref="{ref}" tabindex="0" transform="translate({x/.0254} {-y/.0254})"><title>{escape(text)}</title>')
        for pin,dx,dy,pw,ph,pa,z in LANDS[ref]:
            svg.append(f'<rect transform="rotate({-a}) translate({dx} {-dy}) rotate({-pa})" x="{-pw/2}" y="{-ph/2}" width="{pw}" height="{ph}" rx="3" fill="#b29e75"/>')
        if ref.startswith("J"):
            svg.append('<rect x="-92" y="170" width="184" height="128" rx="8" fill="#527477" stroke="#bdd4c4" stroke-width="4"/>')
        size=49 if min(w,h)>150 else 27 if min(w,h)>60 else 23
        svg.append(f'<rect class="body" x="{-w/2}" y="{-h/2}" width="{w}" height="{h}" rx="7" stroke="#8bb0a5" stroke-width="3" fill="#10272e"/>'
                   f'<text transform="rotate({-90 if w<h and w<60 else 0})" font-size="{size}" font-family="Arial" text-anchor="middle" fill="white" y="{size*.34}">{ref}</text></g>')
    svg.append('</svg>')
    html="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>EMG 05 · 顶面装配索引</title><style>body{background:#eef2ef;color:#123d42;font:16px/1.6 system-ui;margin:auto;max-width:1060px}
header{padding:15px 18px;position:sticky;top:0;background:#eef2ef;box-shadow:0 2px 10px #10272e22}
h2{margin:0 0 10px}button,input{border:1px solid #94aba8;background:white;border-radius:5px;font:inherit;padding:4px 11px;margin:2px}
button{cursor:pointer}button.active,button:hover{background:#123d42;color:white}svg{width:100%;display:block}
.part{cursor:pointer}.part:hover .body,.part.hit .body,.part:focus .body{fill:#9b471f;stroke:#ffe1b6;stroke-width:6}
.dim{opacity:.15}p{margin:5px 0 0}a{color:#126f72;float:right}</style>
<header><a href="report.html">返回审查报告</a><h2>EMG 05　顶面装配索引</h2>
<input id="ref" placeholder="查位号，如 R17" size="15"><span id="buttons"></span>
<p id="detail">悬停或点选器件查看料号与坐标。橙色为正端，青色为负端，紫色为共享参考。</p></header>"""
    html+=''.join(svg)+"""<p>器件框为简化轮廓。坐标以 EDA 参考点为准，生产坐标见贴片文件。</p>
<script>
const q=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s));
function info(g){q('#detail').textContent=g.querySelector('title').textContent}
function select(ch='',ref=''){
  all('[data-ch]').forEach(g=>{
    const hit=ref && g.dataset.ref===ref;
    g.classList.toggle('hit',!!hit);
    g.classList.toggle('dim',ref?!hit:!!ch&&g.dataset.ch!==ch&&g.dataset.ref!=='U7');
    if(hit)info(g)
  });
  all('button').forEach(b=>b.classList.toggle('active',!ref && b.dataset.id===ch));
}
for(let i=0;i<=5;i++){
 const b=document.createElement('button');b.dataset.id=i?String(i):'';b.textContent=i?'CH '+i:'全部';
 b.onclick=()=>{q('#ref').value=''; select(b.dataset.id);q('#detail').textContent=i?'J'+i+'  →  R'+(14+2*i)+' / R'+(15+2*i)+'  →  C'+(38+i)+'  →  U7  引脚 '+(18-2*i)+' / '+(17-2*i):'全板视图 · 90 个器件'};
 q('#buttons').appendChild(b)
}
all('.part').forEach(g=>['mouseenter','focus','click'].forEach(e=>g.addEventListener(e,()=>info(g))));
q('#ref').oninput=e=>{q('#detail').textContent='请输入完整位号';select('',e.target.value.trim().toUpperCase())};select()
</script></html>"""
    (output/"assembly.html").write_text(html,"utf8")

