const p=await eda.dmt_Project.getCurrentProjectInfo();
if(!p?.friendlyName?.startsWith('PrecisionAFE-Smoke-')) throw Error('Wrong project');
const q={projectId:p.uuid,schematicName:'Schematic1',pageName:'P1'};
const points={};
for (const designator of ['R1','C1']){
 const a=await eda.sch_SourcePrimitiveComponent.get({...q,designator});
 if(!a.ok) throw Error(JSON.stringify(a));
 const b=await eda.sch_SourcePin.getGeometry({...q,primitiveId:a.value.primitiveId});
 if(!b.ok || b.value.length!==2) throw Error(JSON.stringify(b));
 for(const pin of b.value) points[designator+'.'+pin.pinNumber]=[pin.x,pin.y];
}
const [r1,r2,c1,c2]=['R1.1','R1.2','C1.1','C1.2'].map(k=>points[k]);
const y=Math.max(r2[1],c2[1])+40;
for(const [net,line] of [['VIN_TEST',[r1,[r1[0]-50,r1[1]]]],
 ['LP_OUT',[r2,[r2[0]+40,r2[1]],[r2[0]+40,y],[c2[0],y],c2]],
 ['BIAS_REF',[c1,[c1[0],c1[1]-50]]]]){
 const w=await eda.sch_SourcePrimitiveWire.add({...q,line,net});
 if(!w.ok) throw Error(JSON.stringify(w));
}
await new Promise(r=>eda.sys_Timer.setTimeoutTimer('afe-save-'+Date.now(),1400,r));
const sch=p.data.find(x=>x.itemType==='Schematic' && x.name==='Schematic1');
const tab=await eda.dmt_EditorControl.openDocument(sch.page[0].uuid);
if(!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('Document not ready');
if(!(await eda.sch_Document.save())) throw Error('Save returned false');
return {saved:true,project:p.friendlyName};
