// Independently reopen a relocated project and verify its persisted board.
const {expected,placement}=__CLI__.args;
await eda.dmt_Project.waitForReady();
let node;
for(let i=0;i<120 && !node;i++){
  const info=await eda.dmt_Project.getCurrentProjectInfo();
  node=info?.data?.find(n=>n.pcb?.uuid && n.schematic?.uuid);
  if(!node)await new Promise(resolve=>eda.sys_Timer.setTimeoutTimer("reopen-"+i,400,resolve));
}
if(!node)throw Error("Cannot reopen project");
const {parts,floating,preview}=__CLI__.args;
let schematic;
if(parts){
  const schTab=await eda.dmt_EditorControl.openDocument(node.schematic.page[0].uuid);
  if(!schTab||!await eda.dmt_EditorControl.waitForDocumentReady(schTab)||
     !await eda.dmt_EditorControl.activateDocument(schTab))throw Error("Cannot reopen schematic");
  const schNets={}, ids={...parts}, mismatches=[];
  for(const {props,pinInfoMap} of Object.values(JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA")).components)){
    const ref=props.Designator;
    if(ids[ref]!==props["Supplier Part"])mismatches.push(ref);
    delete ids[ref];
    for(const [pin,{net}] of Object.entries(pinInfoMap))if(net)(schNets[net]??=[]).push(ref+"."+pin);
  }
  const diff=[...new Set([...Object.keys(expected),...Object.keys(schNets)])].filter(n=>
    expected[n]?.sort().join()!==schNets[n]?.sort().join());
  const checks=await eda.sch_Drc.check(true,false,true);
  const libraryWarnings=checks.filter(c=>__CLI__.args.localLibrary && c.type==="warn" && c.rule==="ATTRMATCHCODE"); const unexpected=checks.filter(c=>!libraryWarnings.includes(c)).filter(c=>c.rule!=="CHECKFLOATPIN"||
      !c.primitives.every(p=>floating.includes(p.designator+"."+p.name)));
  schematic={nets:diff,missing:Object.keys(ids),mismatches,checks,libraryWarnings,unexpected,
    passed:!(diff.length||Object.keys(ids).length||mismatches.length||unexpected.length)};
}
const tab=await eda.dmt_EditorControl.openDocument(node.pcb.uuid);
if(!tab||!await eda.dmt_EditorControl.waitForDocumentReady(tab)||
  !await eda.dmt_EditorControl.activateDocument(tab))throw Error("Cannot reopen PCB");
const drc=await eda.pcb_Drc.check(true,false,true);
const unrouted=(await eda.pcb_Document.getRatlines()).total;
const actual={},components=await eda.pcb_PrimitiveComponent.getAll();
const changes=[];
for(const c of components){
  const ref=c.getState_Designator(),pos=placement[ref];
  if(!pos||Math.hypot(c.getState_X()*.0254-pos[0],c.getState_Y()*.0254-pos[1])>.02 ||
     (c.getState_Rotation()-pos[2]+720)%360!==0)changes.push(ref);
}
for(const {props,pinInfoMap} of Object.values(JSON.parse(await eda.pcb_Net.getNetlist()).components)){
  for(const [pin,{net}] of Object.entries(pinInfoMap))if(net)(actual[net]??=[]).push(props.Designator+"."+pin);
}
const nets=[...new Set([...Object.keys(expected),...Object.keys(actual)])].filter(n=>
  expected[n]?.sort().join()!==actual[n]?.sort().join());
if(preview){
  await eda.pcb_Document.zoomToBoardOutline();
  const png=await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab);
  if(!png?.size||!await eda.sys_FileSystem.saveFileToFileSystem(preview,png))throw Error("Reopen preview failed");
}
return {schematic,passed:(!parts||schematic.passed)&&Array.isArray(drc)&&!drc.length&&unrouted===0&&!changes.length&&!nets.length&&
  components.length===Object.keys(placement).length,drc,unrouted,changes,nets,components:components.length};
