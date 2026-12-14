const project=await eda.dmt_Project.getCurrentProjectInfo();
if(!project?.friendlyName?.startsWith('PrecisionAFE-Smoke-')) throw Error('Not the isolated probe project');
const sch=project.data.find(x=>x.itemType==='Schematic' && x.name==='Schematic1');
if(!sch?.page?.length) throw Error('Probe schematic missing');
const q={projectId:project.uuid,schematicName:sch.name,pageName:sch.page[0].name};
const found=await eda.lib_Device.getByLcscIds(['C25804','C14663']);
const check=r=>{if(!r?.ok) throw Error(JSON.stringify(r));return r.value};
const pins=[];
for(const [i,code,des] of [[0,'C25804','R1'],[1,'C14663','C1']]){
  const part=found.find(x=>x.otherProperty['Supplier Part']===code);
  if(!part?.footprintUuid) throw Error('Missing verified library part '+code);
  const created=check(await eda.sch_SourcePrimitiveComponent.add({...q,libraryUuid:part.libraryUuid,name:part.name,x:300+i*200,y:400,designator:des,rotation:i*90}));
  pins.push(check(await eda.sch_SourcePin.getGeometry({...q,primitiveId:created.primitiveId})));
}
return {pins, q};
