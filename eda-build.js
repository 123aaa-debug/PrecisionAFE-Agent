const args=__CLI__.args;
const check=(r,label)=>{if(!r?.ok) throw Error(label+': '+JSON.stringify(r)); return r.value;};
const delay=ms=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('afe-'+Math.random(),ms,r));
let p, sheet;
for(let i=0;i<35;i++){
 p=await eda.dmt_Project.getCurrentProjectInfo();
 sheet=p?.data?.map(x=>x.schematic||x).find(s=>s.page?.some(x=>x.uuid===args.page));
 if(sheet) break;
 await delay(500);
}
if(!sheet || p.friendlyName!==args.name) throw Error('Wrong target: '+JSON.stringify({name:p?.friendlyName,page:args.page}));
if(!(await eda.dmt_Project.waitForReady(p.uuid,20000))) throw Error('Project tree not ready');
const page=sheet.page.find(x=>x.uuid===args.page);
const q={projectId:p.uuid,schematicName:sheet.name,pageName:page.name};
const ids=[...new Set(args.parts.map(x=>x[1]))];
const devices=await eda.lib_Device.getByLcscIds(ids);
const byId=Object.fromEntries(devices.map(d=>[d.otherProperty['Supplier Part'],d]));
for(const id of ids.filter(id=>!byId[id]?.footprintUuid)){ await delay(400); const hit=(await eda.lib_Device.getByLcscIds([id])).find(d=>d.otherProperty['Supplier Part']===id); if(hit) byId[id]=hit; }
const missing=ids.filter(id=>!byId[id]?.footprintUuid);
if(missing.length) throw Error('No device with footprint: '+missing.join(', '));
const sides={left:[-1,0],right:[1,0],top:[0,-1],bottom:[0,1]};
const tally=[];
for(const [i,[ref,id,nets]] of args.parts.entries()){
 const d=byId[id];
 const x=300+390*(i%6),y=350+210*Math.floor(i/6);
 const obj=check(await eda.sch_SourcePrimitiveComponent.add({...q,libraryUuid:d.libraryUuid,name:d.name,x,y,designator:ref}),ref);
 const pins=check(await eda.sch_SourcePin.getGeometry({...q,primitiveId:obj.primitiveId}),ref+' geometry');
 if(pins.length!==nets.length || nets.some((_,i)=>!pins.some(pin=>String(pin.pinNumber)===String(i+1)))) throw Error(ref+' unexpected pins: '+JSON.stringify(pins));
 for(const pin of pins){
  const delta=sides[String(pin.side).toLowerCase()];
  if(!delta) throw Error(ref+' unknown pin side '+JSON.stringify(pin));
  const net=nets[Number(pin.pinNumber)-1];
  const [u,v]=[pin.x,pin.y];
  check(await eda.sch_SourcePrimitiveWire.add({...q,net,line:[[u,v],[u+60*delta[0],v+60*delta[1]]]}),ref+'.'+pin.pinNumber);
 }
 tally.push({ref,id,part:d.name});
}
check(await eda.sch_SourceDocument.waitForPersistReady({projectId:p.uuid,timeoutMs:25000}),'save to disk');
return tally;
