// Offline API doubles only, no bridge, credentials or active document.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const fn = Object.getPrototypeOf(async function(){}).constructor;
const read = new fn("eda", "__CLI__", fs.readFileSync(require.resolve('../checks/read_placement.js'), 'utf8'));
const target = {project:'P', board:'B', schematic:'S', page:'A', pcb:'D'};
const args = {args:{target}};
const states = data => Object.fromEntries(Object.entries(data).map(([k, v]) => ['getState_'+k, () => v]));
const comp = states({PrimitiveId:'p1', X:100, Y:50, Designator:'C1', Rotation:0, Layer:1});
const hole = states({PrimitiveId:'p2', Designator:'H1'});
const pad = states({PrimitiveId:'p1e0', X:100, Y:50, Rotation:0, Pad:['RECT',30,20]});
const edge = states({Layer:11, StartX:0, StartY:0, EndX:1000, EndY:500});
let docs, reads = 0;
const eda = {
  dmt_Project: {getCurrentProjectInfo: async () => ({uuid:'P'})},
  dmt_SelectControl: {getCurrentDocumentInfo: async () => ({uuid:docs.shift()})},
  dmt_Board: {getAllBoardsInfo: async () => [{uuid:'B',parentProjectUuid:'P',pcb:{uuid:'D'},
    schematic:{uuid:'S',page:[{uuid:'A'}]}}]},
  pcb_PrimitiveComponent: {getAll: async () => {reads++; return [comp,hole]}},
  pcb_PrimitivePad: {getAll: async () => [pad,states({PrimitiveId:'unowned'})]},
  pcb_PrimitiveLine: {getAll: async () => [edge]},
  pcb_PrimitivePolyline: {getAll: async () => []},
};
(async () => {
  docs=['other'];
  await assert.rejects(read(eda,args), /Wrong project/);
  assert.equal(reads,0);
  docs=['D','other'];
  await assert.rejects(read(eda,args), /Wrong project/);
  docs=['D','D'];
  const result=await read(eda,args);
  assert.equal(result.current.parts[0].x,2.54);
  assert.equal(result.current.board.w,25.4);
  assert.equal(result.confirmed_envelopes,false);
  assert.deepEqual(result.omitted,['H1']);
  assert.deepEqual(result.unassignedPads,['unowned']);
  const component = extra => states({PrimitiveId:'p1', X:100, Y:50, Designator:'C1',
                                      Rotation:0, Layer:1, ...extra});
  const capture = (components, pads) => {
    docs=['D','D'];
    eda.pcb_PrimitiveComponent.getAll=async () => components;
    eda.pcb_PrimitivePad.getAll=async () => pads;
    return read(eda,args);
  };
  for (const Pad of [null, ['UNKNOWN', 20], ['RECT', 30], ['CIRCLE', 0]]) {
    const bad = states({PrimitiveId:'p1e0', X:100, Y:50, Rotation:0, Pad});
    await assert.rejects(capture([comp],[bad]), /pad geometry|dimensions/);
  }
  await assert.rejects(capture([component({Layer:99})],[pad]), /layer/);
  const angled = await capture([component({Rotation:89.6,Layer:2})],[pad]);
  assert.equal(angled.current.parts[0].rot_actual,89.6);
  assert.equal(angled.current.parts[0].side,'bottom');
  const npth = states({PrimitiveId:'bare',Hole:['ROUND',100],Metallization:false,X:100,Y:0});
  const holes = await capture([comp],[pad,npth]);
  assert.deepEqual(holes.bareHoles,[{id:'bare',x:2.54,y:0,diameter:2.54}]);
  assert.deepEqual(holes.unassignedPads,['bare']);
  const other=component({PrimitiveId:'p1e2',Designator:'U2'});
  await assert.rejects(capture([comp, other],[states({PrimitiveId:'p1e2e0'})]), /Ambiguous/);
  console.log('PASS mock capture: target, switch, units, omissions, pad shape, layer, angle, ownership');
})().catch(e => {console.error(e);process.exitCode=1});
