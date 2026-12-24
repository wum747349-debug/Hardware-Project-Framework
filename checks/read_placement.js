// Adapted from studio-edul/pcb-layout-skill, MIT, see vendor/README.md and vendor/LICENSE.
// CLI invoke body. Read only. Does not select a tab or confirm access/privacy.
// Changes: require target identity, inventory omissions, reject duplicate names,
// return an unconfirmed placement draft with no assumed board-edge rule.
const target = __CLI__.args.target;
async function verify() {
  const current = await eda.dmt_Project.getCurrentProjectInfo();
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  const board = (await eda.dmt_Board.getAllBoardsInfo()).find(b => b.uuid === target.board);
  if (![target.project, target.board, target.schematic, target.page, target.pcb]
        .every(id => typeof id === 'string' && id.trim()) ||
      current?.uuid !== target.project || doc?.uuid !== target.pcb ||
      (doc.parentProjectUuid && doc.parentProjectUuid !== target.project) ||
      board?.parentProjectUuid !== target.project || board?.pcb?.uuid !== target.pcb ||
      board?.schematic?.uuid !== target.schematic ||
      !board.schematic.page.some(p => p.uuid === target.page)) {
    throw new Error("Wrong project, Board or document. Discard capture.");
  }
}
await verify();
const omitted = [], unassignedPads = [], bareHoles = [];
const COURTYARD_MM = 0.25, COURTYARD_SMALL_MM = 0.15;          // IPC-7351B level N; 0402/0603-size parts 0.15
const MM = 0.0254;
const OUTLINE_LAYER = 11;

const comps = await eda.pcb_PrimitiveComponent.getAll();
const pads = await eda.pcb_PrimitivePad.getAll();
const byComp = {};
for (const p of pads) {
  const id = p.getState_PrimitiveId();
  const owners = comps.filter(c => id.startsWith(c.getState_PrimitiveId() + 'e'));
  if (owners.length > 1) throw new Error("Ambiguous pad ownership: " + id);
  const owner = owners[0];
  if (!owner) {
    unassignedPads.push(id);
    const drill = p.getState_Hole?.();
    if (drill && p.getState_Metallization?.() === false) {
      const x = p.getState_X(), y = p.getState_Y();
      if (drill[0] !== 'ROUND' || ![x,y,drill[1]].every(Number.isFinite) || drill[1] <= 0)
        throw new Error("Unsupported bare hole");
      bareHoles.push({id, x:x*MM, y:y*MM, diameter:drill[1]*MM});
    }
  }
  if (owner) (byComp[owner.getState_PrimitiveId()] ??= []).push(p);
}

const guess = (ref, area) => {
  const p = (ref.match(/^[A-Za-z]+/) || [''])[0].toUpperCase();
  if (['J', 'P', 'CN', 'USB', 'SW'].includes(p)) return 'connector';
  if (['H', 'MH', 'FID', 'TP'].includes(p)) return 'mech';
  if (p === 'U' || p === 'IC') return area > 150 ? 'module' : 'ic';
  if (['Q', 'K', 'F'].includes(p) || (p === 'L' && area > 9) || (p === 'C' && area > 25)) return 'power';
  return 'passive';
};

const parts = [];
for (const c of comps) {
  const ps = byComp[c.getState_PrimitiveId()] || [];
  if (!ps.length) {
    omitted.push(c.getState_Designator() || c.getState_PrimitiveId());
    continue;
  }
  const angle = c.getState_Rotation(), layer = c.getState_Layer();
  if (!Number.isFinite(angle) || ![1, 2].includes(layer)) throw new Error("Unknown component rotation or layer");
  const rot = angle % 360 < 0 ? angle % 360 + 360 : angle % 360;
  const cx = c.getState_X(), cy = c.getState_Y();
  if (![cx, cy].every(Number.isFinite)) throw new Error("Unknown component origin");
  // pad extents in the component frame (un-rotate around the component origin)
  const a = -rot * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a);
  let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
  for (const p of ps) {
    const s = p.getState_Pad();
    const px = p.getState_X(), py = p.getState_Y(), pa = p.getState_Rotation();
    if (!Array.isArray(s) || !['RECT', 'CIRCLE', 'OVAL', 'ELLIPSE'].includes(s[0])
        || ![px, py, pa].every(Number.isFinite)) throw new Error("Unsupported pad geometry");
    const size = [s[1], s[0] === 'CIRCLE' ? s[1] : s[2]];
    if (!size.every(n => Number.isFinite(n) && n > 0)) throw new Error("Invalid pad dimensions");
    const [w, h] = size.map(n => n / 2);
    const pr = (pa - rot) * Math.PI / 180;
    const dx = px - cx, dy = py - cy;
    const lx = dx * ca - dy * sa, ly = dx * sa + dy * ca;
    for (const [u, v] of [[-w, -h], [w, -h], [w, h], [-w, h]]) {
      const qx = lx + u * Math.cos(pr) - v * Math.sin(pr), qy = ly + u * Math.sin(pr) + v * Math.cos(pr);
      x0 = Math.min(x0, qx); x1 = Math.max(x1, qx); y0 = Math.min(y0, qy); y1 = Math.max(y1, qy);
    }
  }
  const margin = Math.max(x1 - x0, y1 - y0) * MM <= 1.6 ? COURTYARD_SMALL_MM : COURTYARD_MM;
  const m = margin / MM;
  x0 -= m; x1 += m; y0 -= m; y1 += m;
  const ox = (x0 + x1) / 2, oy = (y0 + y1) / 2, r = rot * Math.PI / 180;        // courtyard centre back to the board frame
  const odd = rot % 90 !== 0;
  const lw = (x1 - x0) * MM, lh = (y1 - y0) * MM, cosr = Math.abs(Math.cos(r)), sinr = Math.abs(Math.sin(r));
  const w = odd ? lw * cosr + lh * sinr : lw, h = odd ? lw * sinr + lh * cosr : lh;   // odd angle: box around the rotated courtyard
  const ref = c.getState_Designator() || '?';
  parts.push({
    ref, x: +((cx + ox * Math.cos(r) - oy * Math.sin(r)) * MM).toFixed(4), y: +((cy + ox * Math.sin(r) + oy * Math.cos(r)) * MM).toFixed(4),
    w: +w.toFixed(4), h: +h.toFixed(4), rot: odd ? 0 : rot, class: guess(ref, w * h),
    side: layer === 2 ? 'bottom' : 'top', note: odd ? `rotation ${rot} deg: bounding box of the rotated courtyard` : 'pads+' + margin,
    ...(odd ? { rot_actual: rot } : {}),
  });
}

if (!parts.length || parts.some(p => p.ref === '?' || ![p.x,p.y,p.w,p.h].every(Number.isFinite))
    || new Set(parts.map(p => p.ref)).size !== parts.length) {
  throw new Error("Check components, pad ownership and designators.");
}
// Only estimate board limits. Curved edges and cut-outs require separate review.
const pts = [];
for (const l of await eda.pcb_PrimitiveLine.getAll()) if (l.getState_Layer() === OUTLINE_LAYER)
  pts.push([l.getState_StartX(), l.getState_StartY()], [l.getState_EndX(), l.getState_EndY()]);
for (const pl of await eda.pcb_PrimitivePolyline.getAll()) if (pl.getState_Layer() === OUTLINE_LAYER) {
  const src = pl.getState_Polygon().getSource().filter(v => typeof v === 'number');
  for (let i = 0; i + 1 < src.length; i += 2) pts.push([src[i], src[i + 1]]);
}
let board;
if (pts.length) {
  const xs = pts.map(p => p[0] * MM), ys = pts.map(p => p[1] * MM);
  const X0 = Math.min(...xs), Y0 = Math.min(...ys);
  board = { w: +(Math.max(...xs) - X0).toFixed(4), h: +(Math.max(...ys) - Y0).toFixed(4), origin: [+X0.toFixed(4), +Y0.toFixed(4)] };
} else {
  board = { w: 0, h: 0, origin: [0, 0], note: 'no outline found on layer 11: fill in w, h, origin' };
}


await verify();
return {target, bareHoles, omitted, unassignedPads, confirmed_envelopes: false,
        current: {board, parts, zones: {}, keepouts: [], near: [], apart: []}};
