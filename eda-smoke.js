const initial = await eda.dmt_Project.getCurrentProjectInfo();
if (initial?.uuid) throw Error('Expected an empty isolated editor session');
const name='PrecisionAFE-Smoke-'+Date.now();
const uuid=await eda.dmt_Project.createProject(name,name,undefined,undefined,'Isolated CLI integration smoke test',undefined,'eprj3');
if(!uuid) throw Error('Project creation returned no UUID');
let info;
for(let i=0;i<8&&!info;i++){
  await new Promise(r=>eda.sys_Timer.setTimeoutTimer('afe-'+Date.now(),350,r));
  info=await eda.dmt_Project.getProjectInfo(uuid);
}
if (!info || !(await eda.dmt_Project.openProject(uuid)) || !(await eda.dmt_Project.waitForReady())) throw Error('New project did not open');
const sch=await eda.dmt_Schematic.createSchematic();
if(!sch || !(await eda.dmt_Project.waitForReady())) throw Error('Schematic failed');
const si=await eda.dmt_Schematic.getSchematicInfo(sch);
if(!si?.page?.length) throw Error('No new schematic page');
return {name,uuid,sch,page:si.page[0]};
