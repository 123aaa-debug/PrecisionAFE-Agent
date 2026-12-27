// Invoked after schematic generation in the same official CLI session.
const { board, expected, out } = __CLI__.args;
const info = await eda.dmt_Project.getCurrentProjectInfo();
const node = info.data.find(entry => entry.pcb?.uuid && entry.schematic?.uuid);
const tab = await eda.dmt_EditorControl.openDocument(node.pcb.uuid);
if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab)) throw Error("PCB document not ready");
if (!await eda.dmt_EditorControl.activateDocument(tab)) throw Error("Cannot activate PCB");
const routes = __CLI__.args.routes;
if (routes && board.layers===4 && (!await eda.pcb_Layer.setTheNumberOfCopperLayers(4) || await eda.pcb_Layer.getTheNumberOfCopperLayers() !== 4))
  throw Error("Four-layer setup failed");
const mil = mm => Math.round(mm / 0.0254 * 1000) / 1000;
const w = mil(board.width_mm), h = mil(board.height_mm);
const rectangle = eda.pcb_MathPolygon.createPolygon([0, 0, "L", w, 0, w, h, 0, h, 0, 0]);
const outline = await eda.pcb_PrimitivePolyline.create("", 11, rectangle, 1, false);
if (!outline) throw Error("Board outline creation failed");
const holeIds = [];
const diameter = mil(board.hole_diameter_mm);
for (const [i, [x, y]] of board.mounting_holes_mm.entries()) {
  const pad = await eda.pcb_PrimitivePad.create(12, `MH${i + 1}`, mil(x), mil(y), 0,
    ["ELLIPSE", diameter, diameter], "", ["ROUND", diameter], 0, 0, 0, false, 0);
  if (!pad) throw Error(`Mounting hole ${i + 1} was not created`);
  holeIds.push(pad.getState_PrimitiveId());
}
for (const [x,y,d] of board.locating_holes_mm ?? []) {
  const pad=await eda.pcb_PrimitivePad.create(12,"KEY",mil(x),mil(y),0,
    ["ELLIPSE",mil(d),mil(d)],"",["ROUND",mil(d)],0,0,0,false,0);
  if (!pad) throw Error("Connector locating hole was not created");
  holeIds.push(pad.getState_PrimitiveId());
}
if (!await eda.pcb_Document.importChanges(node.schematic.uuid, true)) throw Error("Schematic import failed");
const components = await eda.pcb_PrimitiveComponent.getAll();
if (components.length !== Object.keys(board.placement_mm).length) throw Error("PCB component count differs");
for (const component of components) {
  const reference = component.getState_Designator();
  const target = board.placement_mm[reference];
  if (!target) throw Error(`Missing placement for ${reference}`);
  const [x, y, rotation] = target;
  const moved = await eda.pcb_PrimitiveComponent.modify(component.getState_PrimitiveId(),
    { x: mil(x), y: mil(y), rotation });
  if (!moved) throw Error(`PCB placement failed for ${reference}`);
}
const placementReadback = [];
const padLocation = {};
const silkReadback = [];
for (const component of await eda.pcb_PrimitiveComponent.getAll()) {
  const reference = component.getState_Designator();
  const id = component.getState_PrimitiveId();
  const [x, y, angle] = board.placement_mm[reference];
  const actualX = component.getState_X() * 0.0254;
  const actualY = component.getState_Y() * 0.0254;
  const actualAngle = (component.getState_Rotation() + 360) % 360;
  if (Math.hypot(actualX - x, actualY - y) > 0.05 || Math.abs(actualAngle - angle) > 0.001) {
    throw Error(`PCB placement differs from plan: ${reference} ${actualX},${actualY},${actualAngle}`);
  }
  placementReadback.push({ reference, xMm: actualX, yMm: actualY, angle: actualAngle });
  if (board.reference_xy_mm) {
    const [labelX, labelY] = board.reference_xy_mm[reference];
    const mark = (await eda.pcb_PrimitiveAttribute.getAll(id)).find(a => a.getState_Key() === "Designator");
    if (!mark) throw Error(`No editable designator for ${reference}`);
    const placed = await eda.pcb_PrimitiveAttribute.modify(mark.getState_PrimitiveId(), {
      x: mil(labelX), y: mil(labelY), alignMode: 5, rotation: 0, fontSize: mil(board.silk_mm ?? 0.95),
      lineWidth: 6, valueVisible: true, keyVisible: false,
    });
    if (!placed) throw Error(`Could not align designator ${reference}`);
    const xMm = placed.getState_X() * 0.0254, yMm = placed.getState_Y() * 0.0254;
    if (Math.hypot(xMm - labelX, yMm - labelY) > 0.03 || placed.getState_Rotation() !== 0) {
      throw Error(`Silkscreen position did not persist for ${reference}`);
    }
    silkReadback.push({ reference, xMm, yMm, rotation: 0 });
  }
  if (routes) {
    const mark=(await eda.pcb_PrimitiveAttribute.getAll(id)).find(a=>a.getState_Key()==="Designator");
    if (!mark || !await eda.pcb_PrimitiveAttribute.modify(mark.getState_PrimitiveId(),{valueVisible:false,keyVisible:false}))
      throw Error("Silk "+reference);
  }
  if (routes || board.top_tracks) {
    for (const pad of await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id)) {
      padLocation[`${reference}.${pad.getState_PadNumber()}`] = {
        x: pad.getState_X(), y: pad.getState_Y(), net: pad.getState_Net(),
      };
    }
  }
}
const pcbNetlist = JSON.parse(await eda.pcb_Net.getNetlist());
const actual = {};
for (const { props, pinInfoMap } of Object.values(pcbNetlist.components)) {
  for (const [pin, { net }] of Object.entries(pinInfoMap)) {
    if (net) (actual[net] ??= []).push(`${props.Designator}.${pin}`);
  }
}
for (const net of new Set([...Object.keys(expected), ...Object.keys(actual)])) {
  if (actual[net]?.sort().join() !== expected[net]?.sort().join()) throw Error(`PCB net mismatch: ${net}`);
}
for (const [label, x, y, mmSize = 1.15] of board.silkscreen ?? []) {
  if (!await eda.pcb_PrimitiveString.create(3, mil(x), mil(y), label,
    "default", mil(mmSize), 6, 5, 0, false, 0, false, false)) {
    throw Error(`Could not place PCB silkscreen: ${label}`);
  }
}
for (const [net, from, to, landingMm = 0, path] of board.top_tracks ?? []) {
  const a = padLocation[from], b = padLocation[to];
  if (a?.net !== net || b?.net !== net) throw Error(`Unexpected pad assignment for ${net}`);
  const delta = Math.abs(b.y - a.y);
  if (!path && b.x - a.x < delta + mil(landingMm)) throw Error(`Insufficient horizontal space to route ${net}`);
  const transition = Math.min((a.x + b.x - delta) / 2, b.x - delta - mil(landingMm));
  const vertices = path ? [[a.x,a.y],...path.map(p=>p.map(mil)),[b.x,b.y]]
    : [[a.x, a.y], [transition, a.y], [transition + delta, b.y], [b.x, b.y]];
  for (let i = 1; i < vertices.length; i++) {
    const [x1, y1] = vertices[i - 1], [x2, y2] = vertices[i];
    if (Math.hypot(x2 - x1, y2 - y1) < 0.01) continue;
    const track = await eda.pcb_PrimitiveLine.create(net, 1, x1, y1, x2, y2, 9, true);
    if (!track) throw Error(`Could not draw controlled path for ${net}`);
  }
}
// Explicit top / bottom / top corridors, terminated at both pads. A locked
// stub alone would let the router reconnect by crossing the Kelvin input.
for (const [net,from,to,xMm,path,exit] of board.bridges ?? []) {
  const a=padLocation[from], b=padLocation[to];
  if (a?.net!==net || b?.net!==net || !path.length) throw Error("Bridge mapping "+net);
  const start=[mil(xMm),a.y], bottom=[start,...path.map(pair=>pair.map(mil))];
  const end=bottom[bottom.length-1];
  for (const [x,y] of [start,end]) {
    if (!await eda.pcb_PrimitiveVia.create(net,x,y,12,24)) throw Error("Bridge via "+net);
  }
  for (const [layer,points] of [[1,[[a.x,a.y],start]],[2,bottom],
      [1,[end,...exit.map(pair=>pair.map(mil)),[b.x,b.y]]]]) {
    for (let i=1;i<points.length;i++) {
      const [x,y]=points[i-1], [u,v]=points[i];
      if (Math.hypot(x-u,y-v)<.01) continue;
      if (!await eda.pcb_PrimitiveLine.create(net,layer,x,y,u,v,9,true)) throw Error("Bridge track "+net);
    }
  }
}
await eda.pcb_Document.save();

let routing;
let groundPlane = false;
if (routes) {
  for (const [ref,[net,x,y]] of Object.entries(routes.pads)) {
    const pad=padLocation[ref];
    if (!pad || (pad.net||"")!==net || Math.hypot(pad.x-mil(x),pad.y-mil(y))>.6)
      throw Error("Pad readback "+ref+" "+JSON.stringify([net,x,y,pad]));
  }
  for (const [n,x,y] of routes.vias)
    if (!await eda.pcb_PrimitiveVia.create(n,mil(x),mil(y),12,24)) throw Error("Via "+n);
  for (const [i,[n,z,x,y,u,v]] of routes.lines.entries())
    if (!await eda.pcb_PrimitiveLine.create(n,z,mil(x),mil(y),mil(u),mil(v),routes.widths_mil?.[i] ?? (i>=routes.first_power ? 9 : 6.3),true)) throw Error("Track "+n);
  for (const [n,z,x1,x2,y1=.5,y2=board.height_mm-.5] of routes.planes) {
    const a=mil(x1),b=mil(x2),y=mil(y1),t=mil(y2);
    const polygon=eda.pcb_MathPolygon.createPolygon(routes.plane_paths?.[n]?.map(v=>v==="L"?v:mil(v)) ?? [a,y,"L",b,y,b,t,a,t,a,y]);
    if (!await eda.pcb_PrimitivePour.create(n,z,polygon,"solid",false,n,1,8,false)) throw Error("Plane "+n);
  }
  const filled=await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
  groundPlane=Array.isArray(filled)&&filled.length>=routes.planes.length;
  const lines=await eda.pcb_PrimitiveLine.getAll();
  const vias=await eda.pcb_PrimitiveVia.getAll();
  // LCEDA merges collinear neighbours and splits tee joints. Require complete interval coverage.
  const mismatches=routes.lines.filter(([n,z,x,y,u,v])=>{
    const dx=u-x,dy=v-y,len=Math.hypot(dx,dy);
    const ranges=[];
    for (const l of lines) {
      if (l.getState_Net()!==n || l.getState_Layer()!==z) continue;
      const a=l.getState_StartX()*.0254-x,b=l.getState_StartY()*.0254-y;
      const c=l.getState_EndX()*.0254-x,d=l.getState_EndY()*.0254-y;
      if (Math.max(Math.abs(dx*b-dy*a),Math.abs(dx*d-dy*c))>.002*len) continue;
      ranges.push([(dx*a+dy*b)/len,(dx*c+dy*d)/len].sort((a,b)=>a-b));
    }
    let reached=0;
    for(const [a,b] of ranges.sort((a,b)=>a[0]-b[0])) if(a<reached+.002) reached=Math.max(reached,b);
    return reached<len-.002;
  });
  routing={state:"completed",partial:!!mismatches.length||vias.length!==routes.vias.length,
    lines:lines.length,vias:vias.length,mismatches,fills:filled?.length,stack:await eda.pcb_Layer.getStackup()};
} else {
try {
  const { jobId } = await eda.pcb_Document.startAutoRouting({ optimization: 2, existingPrimitiveMode: "keep",
    engineConfig: { keepExisting: true, layers: [{ id: 1, dir: "H" }, { id: 2, dir: "V" }],
      classes: [
        { name: "AnalogSignal", nets: board.priority_nets, width: 9, priority: 25,
          viaCost: 90, layerCost: { 2: 25 } },
        { name: "Supply", nets: ["GND", "VDD_3V3", "VIN5", "VREG"], width: 12, priority: 10 },
      ] } });
  for (let attempt = 0; attempt < 60; attempt++) {
    routing = await eda.pcb_Document.getAutoJobStatus(jobId);
    if (["completed", "failed", "canceled"].includes(routing?.state)) break;
    await new Promise(resolve => eda.sys_Timer.setTimeoutTimer(`pcb-route-${jobId}-${attempt}`, 1000, resolve));
  }
  if (!["completed", "failed", "canceled"].includes(routing?.state)) {
    await eda.pcb_Document.cancelAutoJob(jobId);
    routing = { state: "canceled", reason: "Time limit reached" };
  }
} catch (error) {
  routing = { state: "failed", reason: error.message };
}
if (routing?.state === "completed" && !routing.partial) {
  const edge = mil(0.5);
  const copper = eda.pcb_MathPolygon.createPolygon([
    edge, edge, "L", w - edge, edge, w - edge, h - edge, edge, h - edge, edge, edge,
  ]);
  const pour = await eda.pcb_PrimitivePour.create("GND", 2, copper, "solid", false, "GND bottom", 1, 8, false);
  if (!pour) throw Error("Could not add bottom ground pour");
  if (board.zones && !await eda.pcb_PrimitivePour.create("GND", 1, copper, "solid", false, "GND top", 1, 10, false)) throw Error("Cannot create top GND pour");
  const filled = await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
  groundPlane = Array.isArray(filled) && filled.length > 0;
}
}
const drc = await eda.pcb_Drc.check(true, false, true);
const ratlines = await eda.pcb_Document.getRatlines();
const unrouted = ratlines?.total ?? (!ratlines?.hasMore ? ratlines?.items?.length : null);
const analogLengths = {};
for (const net of board.priority_nets) analogLengths[net] = await eda.pcb_Net.getNetLength(net);
const layoutIssues = [];
if (!groundPlane) layoutIssues.push("Bottom GND copper did not fill");
const controlledRoutes = [];
if (board.top_tracks?.length) {
  const locked = (await eda.pcb_PrimitiveLine.getAll()).filter(line =>
    line.getState_PrimitiveLock() && line.getState_Layer() === 1);
  const same = (a, b) => Math.hypot(a.x - b.x, a.y - b.y) <= 1;
  for (const [net, from, to] of board.top_tracks) {
    // The router can split locked tracks at tee junctions, so verify connectivity by geometry.
    const remaining = locked.filter(line => line.getState_Net() === net).map(line => [
      { x: line.getState_StartX(), y: line.getState_StartY() },
      { x: line.getState_EndX(), y: line.getState_EndY() },
    ]);
    const reached = [padLocation[from]];
    for (let i = 0; i < reached.length; i++) {
      for (let j = remaining.length - 1; j >= 0; j--) {
        const [start, end] = remaining[j];
        if (!same(reached[i], start) && !same(reached[i], end)) continue;
        reached.push(same(reached[i], start) ? end : start);
        remaining.splice(j, 1);
      }
    }
    if (reached.some(point => same(point, padLocation[to]))) controlledRoutes.push(net);
    else layoutIssues.push(`Controlled top track was not retained: ${net}`);
  }
}
for (const [net, limit] of Object.entries(board.max_route_mm ?? {})) {
  const length = analogLengths[net] * 0.0254;
  if (!(length > 0 && length <= limit)) {
    layoutIssues.push(`${net}: ${length.toFixed(2)} mm (maximum ${limit.toFixed(2)} mm)`);
  }
}
const passed = routing?.state === "completed" && !routing.partial
  && layoutIssues.length === 0 && Array.isArray(drc) && drc.length === 0 && unrouted === 0;
await eda.pcb_Document.save();

const exported = {};
if (passed) {
  for (const [name, file] of [
    ["gerber.zip", await eda.pcb_ManufactureData.getGerberFile("gerber")],
    ["pick-and-place.csv", await eda.pcb_ManufactureData.getPickAndPlaceFile("pick-and-place", "csv", "mm")],
  ]) {
    exported[name] = Boolean(file?.size && await eda.sys_FileSystem.saveFileToFileSystem(`${out}/${name}`, file));
  }
}
await eda.pcb_Document.zoomToBoardOutline();
const image = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab);
const preview = Boolean(image?.size && await eda.sys_FileSystem.saveFileToFileSystem(`${out}/pcb.png`, image));
return {
  boardSizeMm: [board.width_mm, board.height_mm], outline: outline.getState_Polygon().getSource(),
  holeIds, components: components.length, netlistVerified: true, routing, drc,
  unrouted, ratlines: routes ? ratlines : undefined, passed, exported, preview, groundPlane, analogLengths, placementReadback, layoutIssues,
  controlledRoutes, silkReadback, padLocation,
};
