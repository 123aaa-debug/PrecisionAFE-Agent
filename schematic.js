// Async function body executed by the official lceda-pro invoke command.
const { plan, project, previewPath, cached } = __CLI__.args;
let local;
if (cached) {
  await eda.dmt_Project.waitForReady();
  for (let i=0;i<80 && !local?.uuid;i++) {
    local=await eda.dmt_Project.getCurrentProjectInfo();
    if (!local?.uuid) await new Promise(resolve=>eda.sys_Timer.setTimeoutTimer("cache-"+i,400,resolve));
  }
  if (!local?.uuid) throw Error("Local source project unavailable");
}
const id = cached ? local.uuid : await eda.dmt_Project.createProject(project, project, undefined,
  undefined, "Bench analog input / " + plan.input, undefined, "eprj3");
if (!id) throw Error("Cannot create local EPRJ3 project");
let info;
for (let attempt = 0; attempt < 8; attempt++) {
  // Creation and registration with the project tree complete asynchronously.
  await new Promise(resolve => eda.sys_Timer.setTimeoutTimer(`afe-${id}-${attempt}`, 500, resolve));
  if (!cached && !(await eda.dmt_Project.openProject(id))) continue;
  await eda.dmt_Project.waitForReady();
  info = await eda.dmt_Project.getCurrentProjectInfo();
  if (info?.uuid === id) break;
}
if (info?.uuid !== id) throw Error("Wrong EDA project is active");
// This client creates the first board asynchronously after opening a new project.
for (let attempt = 0; attempt < 12 && !info.data?.some(item => item.schematic?.page?.length); attempt++) {
  await new Promise(resolve => eda.sys_Timer.setTimeoutTimer(`board-${id}-${attempt}`, 500, resolve));
  info = await eda.dmt_Project.getCurrentProjectInfo();
}
const schematic = info.data.find(item => item.schematic?.page?.length)?.schematic;
const page = schematic?.page[0];
if (!page) throw Error("EDA did not create a schematic page");
const tab = await eda.dmt_EditorControl.openDocument(page.uuid);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) {
  throw Error("Schematic page is not ready");
}
if (!await eda.dmt_EditorControl.activateDocument(tab)) throw Error("Cannot activate schematic");
const context = { projectId: id, schematicName: schematic.name, pageName: page.name };
function checked(result, purpose) {
  if (!result?.ok) throw Error(`${purpose}: ${JSON.stringify(result?.error ?? result)}`);
  return result.value;
}

const differential = plan.input === "differential";
const parts = plan.parts ?? [
  ["J1", "C492402", 220, 530, { 1: "IN_P", 2: differential ? "IN_N" : "GND", 3: "GND" }],
  ["R1", plan.filter.r_lcsc, 410, 560, { 1: "IN_P", 2: "ADC_P" }],
  ["C1", plan.filter.c_lcsc, 410, 425, { 1: "ADC_P", 2: differential ? "ADC_N" : "GND" }],
  ["U1", "C37593", 680, 530, {
    1: "GND", 3: "GND", 4: "ADC_P", 5: differential ? "ADC_N" : "GND",
    8: "VDD_3V3", 9: "SDA", 10: "SCL",
  }],
  ["J2", "C124378", 1020, 530, { 1: "VDD_3V3", 2: "GND", 3: "SDA", 4: "SCL" }],
  ["C2", "C14663", 700, 390, { 1: "VDD_3V3", 2: "GND" }],
  ["R3", "C25804", 960, 420, { 1: "VDD_3V3", 2: "SDA" }],
  ["R4", "C25804", 960, 365, { 1: "VDD_3V3", 2: "SCL" }],
];
if (!plan.parts && differential) parts.splice(2, 0,
  ["R2", plan.filter.r_lcsc, 410, 500, { 1: "IN_N", 2: "ADC_N" }]);

const library = new Map();
const expected = {};
const layout = plan.schematic_layout;
const directPins = new Set(layout?.links.flatMap(([, a, b]) => [a, b]));
const pinLocation = new Map();
for (const [ref, lcsc, x, y, nets, rotation = 0] of parts) {
  if (!cached && !library.has(lcsc)) {
    const hits = await eda.lib_Device.search(lcsc);
    const match = hits.find(item => item.supplierId === lcsc);
    if (!match) throw Error(`System library has no exact match for ${lcsc}`);
    library.set(lcsc, match);
  }
  const { libraryUuid, name } = library.get(lcsc) ?? {};
  const passive = /^[RC]\d+$/.test(ref);
  const placed = cached ? {designator:ref, primitiveId:cached[ref]} : checked(await eda.sch_SourcePrimitiveComponent.add({
    ...context, libraryUuid, name, x, y, designator: ref, rotation, mirror: false,
    properties: passive ? { Name: "={Value}" } : undefined,
  }), `Cannot place ${ref} (${lcsc})`);
  if (placed.designator !== ref) throw Error(`Unexpected reference for ${ref}: ${placed.designator}`);
  if (plan.input === "photo" && lcsc === "C92494") checked(await eda.sch_SourcePrimitiveComponent.updateAttribute({
    ...context, primitiveId: placed.primitiveId, key: "Name", valueVisible: true,
    x: x - 86, y: y - 39, rotation: 0,
  }), "Cannot align amplifier caption");
  if (passive) checked(await eda.sch_SourcePrimitiveComponent.updateAttribute({
    ...context, primitiveId: placed.primitiveId, key: "Name",
    valueVisible: true, x: x - 10, y: y - 14, rotation: 0,
  }), `Cannot show value of ${ref}`);
  const pins = checked(await eda.sch_SourcePin.getGeometry({
    ...context, primitiveId: placed.primitiveId,
  }), `Cannot read ${ref} pin geometry`);
  for (const [pinNumber, net] of Object.entries(nets)) {
    const pin = pins?.find(p => p.pinNumber === pinNumber);
    if (!pin) throw Error(`Missing pin ${ref}.${pinNumber}`);
    const terminal = `${ref}.${pinNumber}`;
    pinLocation.set(terminal, pin);
    (expected[net] ??= []).push(terminal);
    if (directPins.has(terminal)) continue;
    const step = layout ? 30 : 20;
    const d = { right: [step, 0], top: [0, step], left: [-step, 0], bottom: [0, -step] }[pin.side];
    if (!d) throw Error(`Missing orthogonal pin ${ref}.${pinNumber}`);
    const turn = plan.input === "photo" && (pin.side === "top" || pin.side === "bottom");
    const endX = turn ? pin.x+40 : pin.x + d[0], endY = pin.y + (turn ? Math.sign(d[1])*10 : d[1]);
    checked(await eda.sch_SourcePrimitiveWire.add({
      ...context, line: turn ? [pin.x,pin.y,pin.x,endY,endX,endY] : [pin.x, pin.y, endX, endY], net,
    }), `Cannot connect ${terminal} to ${net}`);
    checked(await eda.sch_SourcePrimitiveAttribute.addNetLabel({
      ...context, net, x: endX, y: endY,
      rotation: turn ? 0 : { right: 0, top: 90, left: 180, bottom: 270 }[pin.side],
    }), `Cannot label ${terminal} as ${net}`);
  }
}

for (const [net, a, b, waypoints] of layout?.links ?? []) {
  const start = pinLocation.get(a);
  const end = pinLocation.get(b);
  if (!waypoints && (start.side !== "right" || end.side !== "left" || end.x - start.x < 15)) {
    throw Error(`Direct schematic link is not left-to-right: ${a} → ${b}`);
  }
  const jog = Math.round((start.x + end.x) / 10) * 5;
  const line = waypoints ? [start.x,start.y,...waypoints.flat(),end.x,end.y] : start.y === end.y
    ? [start.x, start.y, end.x, end.y]
    : [start.x, start.y, jog, start.y, jog, end.y, end.x, end.y];
  checked(await eda.sch_SourcePrimitiveWire.add({ ...context, line, net }), `Cannot draw ${net}`);
}

for (const [label, [left, bottom, right, top]] of layout?.modules ?? []) {
  checked(await eda.sch_SourcePrimitiveRectangle.add({
    ...context, x: left, y: bottom, width: right - left, height: top - bottom,
  }), `Cannot draw schematic module ${label}`);
  checked(await eda.sch_SourcePrimitiveText.add({
    ...context,
    text: label, x: left + 12, y: top - 22,
  }), `Cannot label schematic module ${label}`);
}

checked(await eda.sch_SourceDocument.waitForPersistReady({ projectId: id, timeoutMs: 20000 }),
  "Cannot flush schematic to disk");
const barrier = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 15000 });
if (!barrier?.ok) throw Error("Schematic changes did not settle");
if (layout) {
  const boxes = await eda.sch_PrimitiveRectangle.getAll();
  const titles = new Set((await eda.sch_PrimitiveText.getAll()).map(item => item.getState_Content()));
  for (const [label, [left, bottom, right, top]] of layout.modules) {
    // Source rectangles read back their first Y coordinate as the lower edge in 4.1.128.
    const found = boxes.some(box => box.getState_TopLeftX() === left && box.getState_TopLeftY() === bottom
      && box.getState_Width() === right - left && box.getState_Height() === top - bottom);
    if (!found || !titles.has(label)) throw Error(`Schematic module readback differs: ${label}`);
  }
}
const netlist = JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA"));
const actual = {};
const identity = new Map(parts.map(([ref, lcsc]) => [ref, lcsc]));
for (const { props, pinInfoMap } of Object.values(netlist.components)) {
  const ref = props.Designator;
  if (identity.get(ref) !== props["Supplier Part"]) throw Error(`Unexpected part in netlist: ${ref}`);
  identity.delete(ref);
  for (const [pin, { net }] of Object.entries(pinInfoMap)) {
    if (net) (actual[net] ??= []).push(`${ref}.${pin}`);
  }
}
if (identity.size) throw Error(`Missing parts in netlist: ${[...identity.keys()]}`);
for (const net of new Set([...Object.keys(expected), ...Object.keys(actual)])) {
  if (expected[net]?.sort().join() !== actual[net]?.sort().join()) {
    throw Error(`Netlist mismatch on ${net}: expected ${expected[net]}, got ${actual[net]}`);
  }
}
const checks = await eda.sch_Drc.check(true, false, true);
// This single-channel design leaves ALERT/RDY, AIN2 and AIN3 unused.
const allowed = plan.floating ?? ["U1.2","U1.6","U1.7"];
const unexpectedChecks = checks.filter(check => check.rule !== "CHECKFLOATPIN"
  || !check.primitives.every(p => allowed.includes(p.designator+"."+p.name)));
if (previewPath && !unexpectedChecks.length) {
  const png = await eda.sch_ManufactureData.getPngFile("schematic", { width: 1600 });
  if (!png || !(await eda.sys_FileSystem.saveFileToFileSystem(previewPath, png))) {
    throw Error("Cannot save schematic preview");
  }
}
return { project, page: page.name, projectRoots: await eda.sys_FileSystem.getProjectsPaths(),
  expected, actual, netlistVerified: true, netlist, checks, unexpectedChecks,
  modules: layout?.modules.map(([label]) => label) ?? [], wiredLinks: layout?.links ?? [] };

