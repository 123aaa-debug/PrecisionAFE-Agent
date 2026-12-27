// Direct five-channel routing in mil. All signal vertices derive from actual pad positions.
const {plan,out,expected,inspectOnly}=__CLI__.args;
const board=plan.board;
const info=await eda.dmt_Project.getCurrentProjectInfo();const node=info.data.find(n=>n.schematic?.name==="Schematic1");const tab=await eda.dmt_EditorControl.openDocument(node.pcb.uuid);await eda.dmt_EditorControl.waitForDocumentReady(tab);await eda.dmt_EditorControl.activateDocument(tab);
const mil=x=>Math.round(x/.0254*1000)/1000;
const check=(v,m)=>{if(!v)throw Error(m);return v;};
check((await eda.pcb_PrimitiveComponent.getAll()).length===0 &&
    !(await eda.pcb_PrimitiveLine.getAll()).length && !(await eda.pcb_PrimitiveVia.getAll()).length,"PCB is not blank");
{
  check(await eda.pcb_Document.importChanges(node.schematic.uuid,true),"Import failed");
  for(const c of await eda.pcb_PrimitiveComponent.getAll()){
    const ref=c.getState_Designator(),p=board.placement_mm[ref];
    if(!p)continue;
    const [x,y,rotation]=[mil(p[0]),mil(p[1]),p[2]],id=c.getState_PrimitiveId();
    check(await eda.pcb_PrimitiveComponent.modify(id,{x,y,rotation}),ref);
    const mark=(await eda.pcb_PrimitiveAttribute.getAll(id)).find(a=>a.getState_Key()==="Designator");
    const markAt=ref.startsWith("J")?[x,y+300]:["U7","U9"].includes(ref)?[x,y]:null;
    check(await eda.pcb_PrimitiveAttribute.modify(mark.getState_PrimitiveId(),{
      x:markAt?.[0]??x,y:markAt?.[1]??y,rotation:0,fontSize:40,lineWidth:6,
      alignMode:5,keyVisible:false,valueVisible:!!markAt}),"silk "+ref);
  }
}
const pads={},placement={},actual={};
for(const c of await eda.pcb_PrimitiveComponent.getAll()){
  const ref=c.getState_Designator(),target=board.placement_mm[ref];
  const xy=[c.getState_X()*.0254,c.getState_Y()*.0254,(c.getState_Rotation()+360)%360];
  placement[ref]=xy;
  if(target)check(target.every((v,i)=>Math.abs(xy[i]-v)<.01),"Placement "+ref);
  if(target||ref==="U7"||ref==="R10"){
    for(const pin of await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId())){
      const k=ref+"."+pin.getState_PadNumber();
      (pads[k]??=[]).push([pin.getState_X(),pin.getState_Y(),pin.getState_Net()]);
    }
  }
}
check(Object.keys(placement).length===90 && !placement.U8,"Unexpected PCB inventory");
for(const [a,b,d] of board.controller_bounds_mm){
  check(Math.hypot(placement[a][0]-placement[b][0],placement[a][1]-placement[b][1])<=d,"Distance "+a+" "+b);
}
const pcb=JSON.parse(await eda.pcb_Net.getNetlist());
for(const {props,pinInfoMap} of Object.values(pcb.components)){
  for(const [pin,{net}] of Object.entries(pinInfoMap))if(net)(actual[net]??=[]).push(props.Designator+"."+pin);
}
const mismatch=[...new Set([...Object.keys(expected),...Object.keys(actual)])].filter(n=>
  expected[n]?.sort().join()!==actual[n]?.sort().join());
if(mismatch.length)return {mismatch,actual,placement};
const {traces,vias}=routing;
for(const [key,points] of Object.entries(routing.pads)){
  const live=pads[key];
  check(live?.length===points.length && points.every(([x,y])=>
     live.some(([u,v])=>Math.hypot(x-u,y-v)<.1)),"Library geometry drift "+key);
}
for(const [i,[x,y]] of board.mounting_holes_mm.entries()){
  const d=mil(board.hole_diameter_mm);
  check(await eda.pcb_PrimitivePad.create(12,"MH"+(i+1),mil(x),mil(y),0,["ELLIPSE",d,d],"",["ROUND",d],0,0,0,false,0),"NPTH");
}
for(const [net,x,y] of vias)
  check(await eda.pcb_PrimitiveVia.create(net,x,y,12,24),"via "+net);
for(const [net,layer,x,y,u,v,w] of traces)
  check(await eda.pcb_PrimitiveLine.create(net,layer,x,y,u,v,w,true),"route "+net);
for(const [text,x,y,size] of [
  ["EMG  /  05",2020,-1490,70],["DIRECT    REV C",2020,-1590,36],
  ["SIMULATOR ONLY",2020,-1670,33],["1 REF   2 +   3 -",2020,-1800,35],
  ["SWD",1300,-214,34],["UART",1810,-214,34],["RADIO",2180,-440,34],
  ["BAT",150,-575,32],["+",55,-777,26],["-",55,-704,26],
  ["5V",145,-1320,32],["USB  5V",870,-115,32],
  ["ANALOG",407,-1580,33],["REF",357,-1740,32],["PWR",330,-1440,33]
]){
  check(await eda.pcb_PrimitiveString.create(3,x,y,text,"default",size,6,5,0,false,0,false,false),text);
}
const filled=await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
const drc=await eda.pcb_Drc.check(true,false,true);
const unrouted=(await eda.pcb_Document.getRatlines()).total;
const lines=await eda.pcb_PrimitiveLine.getAll();
const lengths={},issues=[];
const readVias=await eda.pcb_PrimitiveVia.getAll();
check(readVias.length===vias.length && !readVias.some(v=>board.priority_nets.includes(v.getState_Net())),"Input via or missing vias");
// The editor joins collinear segments. Compare actual net lengths, not segment counts.
check(lines.length>0 && lines.every(l=>l.getState_PrimitiveLock()),"Unlocked tracks");
for(const net of board.priority_nets){
  const tracks=lines.filter(l=>l.getState_Net()===net);
  const length=await eda.pcb_Net.getNetLength(net)*.0254;
  lengths[net]=length;
  if(!(length>0 && length<=board.max_route_mm[net]) ||
     !tracks.length || tracks.some(l=>l.getState_Layer()!==1||!l.getState_PrimitiveLock()))issues.push(net);
}
await eda.pcb_Document.save();
const passed=!!filled?.length && drc.length===0 && unrouted===0 && !issues.length;
if(passed){
  for(const [name,file] of [["gerber.zip",await eda.pcb_ManufactureData.getGerberFile("gerber")],
       ["pick-and-place.csv",await eda.pcb_ManufactureData.getPickAndPlaceFile("pick-and-place","csv","mm")]]){
    check(file?.size && await eda.sys_FileSystem.saveFileToFileSystem(out+"/"+name,file),name);
  }
}
await eda.pcb_Document.zoomToBoardOutline();
const image=await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab);
check(image?.size && await eda.sys_FileSystem.saveFileToFileSystem(out+"/pcb.png",image),"preview");
return {passed,netlistVerified:true,placement,unrouted,drc,issues,lengths,planeRegions:filled?.length,traces,vias,startedBlank:true,viaCount:readVias.length,trackCount:lines.length};
