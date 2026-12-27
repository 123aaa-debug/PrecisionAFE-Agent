// Official LCEDA CLI script. P1-P3 are fixed, P4 is a new passive front end.
const {plan,out,legacy} = __CLI__.args;
await eda.dmt_Project.waitForReady();
let info, sch;
for(let i=0;i<120&&!sch;i++){
  info=await eda.dmt_Project.getCurrentProjectInfo();
  sch=info?.data?.find(n=>n.schematic?.name==="Schematic1" && n.schematic.page?.length===4 && n.pcb?.uuid)?.schematic;
  if(!sch)await new Promise(resolve=>eda.sys_Timer.setTimeoutTimer("emg-load-"+i,400,resolve));
}
if(!sch)throw Error("Controller template not ready");
const tab = await eda.dmt_EditorControl.openDocument(sch.page.find(p=>p.name==="P4").uuid);
if(!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab) ||
   !await eda.dmt_EditorControl.activateDocument(tab)) throw Error("P4 not ready");
const ctx={projectId:info.uuid,schematicName:sch.name,pageName:"P4"};
function ok(r){ if(!r.ok)throw Error(JSON.stringify(r.error));return r.value; }
const pins={}, lib={}, expected={};
for (const [ref,code,x,y,nets,rotation=0] of plan.parts){
  lib[code] ??= (await eda.lib_Device.search(code)).find(c=>c.supplierId===code);
  const {name,libraryUuid}=lib[code];
  const {primitiveId}=ok(await eda.sch_SourcePrimitiveComponent.add({...ctx,name,libraryUuid,x,y,
    designator:ref,rotation,mirror:false,properties:{Name:ref[0]==="J"?"={Manufacturer Part}":"={Value}"}}));
  for (const pin of ok(await eda.sch_SourcePin.getGeometry({...ctx,primitiveId}))){
    const id=ref+"."+pin.pinNumber;
    pins[id]=pin;
    (expected[nets[pin.pinNumber]]??=[]).push(id);
  }
}
// Two approved capacitors share a PCB land but have reversed symbol pin order.
for(let i=39;i<=43;i++){
  if(!(pins["C"+i+".2"].y>pins["C"+i+".1"].y))throw Error("Capacitor pin direction C"+i);
}
async function wire(net,line){
  ok(await eda.sch_SourcePrimitiveWire.add({...ctx,net,line}));
}
async function label(net,x,y,rotation=0){
  ok(await eda.sch_SourcePrimitiveAttribute.addNetLabel({...ctx,net,x,y,rotation}));
}
for (const [net,a,b] of plan.schematic_layout.links){
  const start=pins[a],end=pins[b];
  if(a[0]==="J"){
    const jog=start.x+(a.endsWith(".2")?50:30);
    await wire(net,[start.x,start.y,jog,start.y,jog,end.y,end.x,end.y]);
  }else{
    await wire(net,[start.x,start.y,end.x,start.y,end.x,end.y]);
    await wire(net,[end.x,start.y,end.x+45,start.y]);
    await label(net,end.x+45,start.y);
  }
}
for(let i=1;i<=5;i++){
  const p=pins["J"+i+".1"];
  await wire("RLD_BUS",[p.x,p.y,p.x+15,p.y,p.x+15,p.y+25,p.x+30,p.y+25]);
  await label("RLD_BUS",p.x+30,p.y+25);
}
for(const [pin,net,s] of [["1","参考电极",-1],["2","RLD_BUS",1]]){
  const p=pins["R26."+pin];
  await wire(net,[p.x,p.y,p.x+s*50,p.y]);
  await label(net,p.x+s*50,p.y,s===1?0:180);
}
const titles=[];
for(const [text,[x,y,r,t]] of plan.schematic_layout.modules){
  ok(await eda.sch_SourcePrimitiveRectangle.add({...ctx,x,y,width:r-x,height:t-y}));
  ok(await eda.sch_SourcePrimitiveText.add({...ctx,text,x:x+12,y:t-20}));
  titles.push(text);
}
ok(await eda.sch_SourcePrimitiveText.add({...ctx,x:620,y:245,text:"BENCH ONLY    /    1 RLD    2 IN+    3 IN-"}));
ok(await eda.sch_SourceDocument.waitForPersistReady({projectId:info.uuid,timeoutMs:20000}));
ok(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:15000}));
const texts=(await eda.sch_PrimitiveText.getAll()).map(t=>t.getState_Content());
if(titles.some(t=>!texts.includes(t)) || (await eda.sch_PrimitiveRectangle.getAll()).length!==6)
  throw Error("P4 module readback failed");
const netlist=JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA"));
const actual={},bom={};
for(const {props:p,pinInfoMap} of Object.values(netlist.components)){
  const ref=p.Designator;
  bom[ref]=[p["Supplier Part"],p["Manufacturer Part"],p.Value,p["Supplier Footprint"]];
  for(const [pin,{net}] of Object.entries(pinInfoMap))if(net)(actual[net]??=[]).push(ref+"."+pin);
}
for(const [ref,code] of [...plan.parts,...Object.entries(legacy)]){
  if(bom[ref]?.[0]!==code)throw Error("Part mismatch "+ref);
}
for(let ch=1;ch<=5;ch++){
  expected["CH"+ch+"P"].push("U7."+(18-2*ch));
  expected["CH"+ch+"N"].push("U7."+(17-2*ch));
}
expected["参考电极"].push("R12.2","C25.2","U7.63");
const checks=await eda.sch_Drc.check(true,false,true);
const png=await eda.sch_ManufactureData.getPngFile("schematic",{width:1800});
if(!png?.size||!await eda.sys_FileSystem.saveFileToFileSystem(out+"/schematic.zip",png))throw Error("Preview failed");
const errors=Object.keys(expected).filter(n=>expected[n].sort().join()!==actual[n]?.sort().join());
return {bom,actual,expected,errors,checks,titles,netlistVerified:!errors.length && !bom.U8 && Object.keys(bom).length===90};

