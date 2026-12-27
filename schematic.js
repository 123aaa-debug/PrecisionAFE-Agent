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
if (__CLI__.args.verifyExisting && cached) {
  const read = JSON.parse(await eda.sch_Netlist.getNetlist("JLCEDA")).components;
  const prior=Object.fromEntries(Object.values(read).map(c=>[c.props.Designator,c.pinInfoMap]));
  for (const [r,,,,pins] of parts) {
    for (const [i,n] of Object.entries(pins)) {
      (expected[n]??=[]).push(r+"."+i);
      if (layout?.wires || prior[r]?.[i]?.net || directPins.has(r+"."+i)) continue;
      const pin=checked(await eda.sch_SourcePin.getGeometry({...context,primitiveId:cached[r]}),"Missing pin geometry "+r).find(p=>p.pinNumber===i);
      const x=pin.x+(pin.side==="left"?-30:30),y=pin.y;
      checked(await eda.sch_SourcePrimitiveWire.add({...context,line:[pin.x,y,x,y],net:n}),"Recover wire "+r);
      checked(await eda.sch_SourcePrimitiveAttribute.addNetLabel({...context,net:n,x,y,rotation:pin.side==="left"?180:0}),"Recover label "+r);
    }
  }
  checked(await eda.sch_SourceDocument.waitForPersistReady({projectId:id,timeoutMs:20000}),"Flush recovered labels");
} else {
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
  if (passive && plan.input !== "eeg8" && plan.input !== "coin_ntc") checked(await eda.sch_SourcePrimitiveComponent.updateAttribute({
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
    if (directPins.has(terminal) || (plan.input === "eeg8" && /^C[1-8]$/.test(ref))) continue;
    const step = plan.input === "eeg8" ? 15 : layout ? 30 : 20;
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
  if (plan.input === "eeg8" && waypoints) {
    const i = Number(b.split(".")[1])-1;
    const tee = pinLocation.get("C"+(1+Math.floor(i/2))+"."+(1+i%2));
    if (tee.x !== waypoints[0][0] || tee.y !== start.y || tee.y !== end.y)
      throw Error("Invalid filter junction "+JSON.stringify({tee,start,end}));
    for(const line of [[start.x,start.y,tee.x,tee.y],[tee.x,tee.y,end.x,end.y]])
      checked(await eda.sch_SourcePrimitiveWire.add({...context,line,net}), "EEG junction "+net);
    continue;
  }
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

if (plan.input==="air8") {
  const notes=["AIR8    /    40K","40 kHz   •   AIR ONLY","8 TX   /   8 RX","SEPARATE ARRAYS","NO HUMAN USE","","J19   /   5V 1A","1    +5V","2    GND","J21   /   USB-C","UART   115200","","J17   /   JTAG","1V8 TARGET ONLY","NO 3V3 PROBE","","U32   /   NPU","MCXN947VKLT","J22   /   SWD","3 MHz   MODE 0","","J18   /   VIDEO","DVI RGB   480p","NO AUDIO OR DDC","","SAMPLING","12 BIT x 8","600 kS/s EACH","SD0 ... SD7","TWO SYNC GROUPS","","TX0 ... TX7","5 V VIA 680R","PASSIVE LOAD","3.3 nF MAX"];
  for (const [i,text] of notes.entries()) if (text)
    checked(await eda.sch_SourcePrimitiveText.add({...context,x:3460,y:1510-40*i,text}),"Interface note");
}
if (plan.input==="eeg8") {
  for(const [x,y,text] of [
    [610,335,"SPI2 MODE 1    /    DRDY FALLING"],
    [610,315,"INTERNAL CLOCK    /    START BY COMMAND"],
    [610,295,"SIMULATOR ONLY    /    NO HUMAN USE"],
    ...(plan.power?[[970,752,plan.power.port==="usb_c"?"J2    5 V   USB-C   /   POWER ONLY":"J2    6 V   DC   /   + CENTRE"],
    [970,722,"J5    1S   /   BAT+   TS   GND"],[970,692,"PROTECTED PACK ONLY"],
    [970,662,"NO HUMAN CONNECTION"]]:[[970,768,"J2    REGULATED POWER"]]),[970,623,"J3    USART3    /    3V3"],
    [970,478,"J4    SWD    /    VTREF"],[970,318,"J1    N THEN P    /    CH8 TO CH1"],
    [30,21,"EEG 08     /     DIFFERENTIAL ACQUISITION                                      ADS1299IPAGR     +     STM32F405RGT6                                     REV "+(plan.power?"C":"A")]])
    checked(await eda.sch_SourcePrimitiveText.add({...context,x,y,text}),"Interface note");
}
checked(await eda.sch_SourceDocument.waitForPersistReady({ projectId: id, timeoutMs: 20000 }),
  "Cannot flush schematic to disk");
if (__CLI__.args.persistOnly) return {persisted:true};
}
const barrier = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: plan.input==="air8" ? 60000 : 15000 });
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
if (previewPath && (plan.input==="air8" || !unexpectedChecks.length || plan.input === "eeg8" || plan.input === "coin_ntc")) {
  const png = await eda.sch_ManufactureData.getPngFile("schematic", { width: plan.input === "air8" ? 6000 : plan.input === "eeg8" ? (plan.power?4800:3200) : 1600 });
  if (!png || !(await eda.sys_FileSystem.saveFileToFileSystem(previewPath, png))) {
    throw Error("Cannot save schematic preview");
  }
}
return { project, page: page.name, projectRoots: await eda.sys_FileSystem.getProjectsPaths(),
  expected, actual, netlistVerified: true, netlist, checks, unexpectedChecks,
  modules: layout?.modules.map(([label]) => label) ?? [], wiredLinks: layout?.links ?? [] };
