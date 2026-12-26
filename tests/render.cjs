'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')
const os = require('node:os')
const {trustedSheet, textLayers, intersections, renderPreview} = require('../checks/render.cjs')
const sample = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 80"><rect width="200" height="80" fill="white"/><g font-size="18"><text x="8" y="30">R1</text><text x="9" y="30">X</text><text x="120" y="60">Y</text></g></svg>'
assert.throws(() => trustedSheet('<svg><image href="file:///data"/></svg>'))
assert.throws(() => trustedSheet('<svg><path fill="url(http://example.com/data)"/></svg>'))
trustedSheet(sample)
const layers = textLayers(sample)
assert.equal(layers.length, 3)
assert.match(layers[0].svg, /font-size="18"/)
assert.doesNotMatch(layers[0].svg, /rect|>X</)
assert.equal(textLayers(sample.replace('R1', '<tspan>R1</tspan>')).length, 0)
const base = {x: 0, y: 0, right: 20, bottom: 10, name: 'a'}
assert.deepEqual(intersections([base, {...base, x: 19, name: 'b'}]), [['a','b']])
assert.deepEqual(intersections([base, {...base, x: 20, right: 30}]), [])
console.log('PASS SVG selection and bounds')

async function rasterTest() {
  try { require.resolve('sharp') } catch { console.log('SKIP optional sharp rendering'); return }
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'hpf-render-'))
  const input = path.join(tmp, 'test.svg'), out = path.join(tmp, 'out.png')
  try {
    await fs.writeFile(input, sample)
    const result = await renderPreview(input, out)
    assert.equal(result.measured, 3)
    assert.deepEqual(result.pairs, [['1 R1','2 X']])
    await assert.rejects(renderPreview(input, out), {code: 'EEXIST'})
    console.log('PASS raster overlap and overwrite protection')
  } finally {
    for (const file of [input,out]) await fs.rm(file,{force:true})
    await fs.rmdir(tmp)
  }
}
rasterTest().catch(err => { console.error(err); process.exitCode = 1 })
