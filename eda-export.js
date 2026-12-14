const page = __CLI__.args?.page;
if (!page) throw Error('page UUID required');
let project;
for (let i=0;i<30;i++) {
    project=await eda.dmt_Project.getCurrentProjectInfo();
    if(project?.data?.some(x=>x.page?.some(y=>y.uuid===page)||x.schematic?.page?.some(y=>y.uuid===page))) break;
    await new Promise(resolve=>eda.sys_Timer.setTimeoutTimer('afe-tree-'+Date.now(),550,resolve));
}
if (!project || !(await eda.dmt_Project.waitForReady(project.uuid,20000))) throw Error('Project tree not ready');
const tab = await eda.dmt_EditorControl.openDocument(page);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab,20000))) throw Error('Schematic not ready');
const c = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:35000});
if (!c?.ok) throw Error('Consistency: '+JSON.stringify(c));
const file = await eda.sch_ManufactureData.getNetlistFile('AFE_native','Protel2');
if (!file?.size) throw Error('Native netlist empty');
const net = await file.text();
if (!net.startsWith('PROTEL NETLIST 2.0')) throw Error('Export format not Protel2');
return net;
