'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')
const os = require('node:os')
const {trustedSheet, textLayers, intersections, renderPreview, checkPreview} = require('../checks/render.cjs')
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
const next = {...base, name: 'b', x: 21, right: 31}
for (const [box, expected] of [[next, [['a', 'b']]], [{...next, x: 24}, []],
                              [{...next, y: 9, bottom: 19}, []], [{...next, x: 19}, []]]) {
  const nearby = []
  intersections([base, box], nearby)
  assert.deepEqual(nearby, expected)
}
console.log('PASS SVG selection, bounds and adjacent labels')

async function rasterTest() {
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'hpf-render-'))
  const input = path.join(tmp, 'test.svg'), out = path.join(tmp, 'out.png')
  const snapshot = path.join(tmp, 'first')
  const kept = path.join(snapshot, 'source.svg'), image = path.join(snapshot, 'preview.png')
  const fresh = path.join(tmp, 'fresh.svg')
  const missing = path.join(tmp, 'missing.png')
  function diagnose(svg, png, status, expected) {
    const result = require('node:child_process').spawnSync(process.execPath,
      [require.resolve('../checks/render.cjs'), '--check', fresh, svg, png], {encoding: 'utf8'})
    const lines = (result.stdout + result.stderr).trim().split(/\r?\n/)
    assert.equal(result.status, status, lines.join('\n'))
    assert.equal(lines.length, expected.length)
    for (const prefix of expected) assert.ok(lines.some(line => line.startsWith(prefix)), lines)
  }
  try {
    await fs.writeFile(input, sample + '\r\n')
    await fs.writeFile(fresh, sample + '\n')
    assert.equal(await checkPreview(fresh, input), null)
    await assert.rejects(checkPreview(input, input), /separate regenerated/)
    for (const changed of [sample.replace('R1', 'R2'), sample.replace('width="200"', 'width="199"')]) {
      await fs.writeFile(fresh, changed + '\n')
      assert.match(await checkPreview(fresh, input), /SVG differs/)
    }
    diagnose(input, missing, 1, ['REVIEW SVG', 'UNVERIFIED PNG'])
    await assert.rejects(checkPreview(fresh, input, missing), /PNG:[\s\S]*SVG differs/)
    console.log('PASS stale text and non-copper geometry')
    try { require.resolve('sharp') } catch { console.log('SKIP optional sharp rendering'); return }
    const result = await renderPreview(input, snapshot, true)
    await assert.rejects(renderPreview(input, snapshot, true), {code: 'EEXIST'})
    await fs.writeFile(input, sample.replace('R1', 'R2'))
    assert.equal(await fs.readFile(kept, 'utf8'), sample + '\r\n')
    await fs.writeFile(fresh, sample + '\n')
    assert.equal(await checkPreview(fresh, kept, image), null)
    await renderPreview(input, out)
    assert.match(await checkPreview(fresh, kept, out), /PNG differs/)
    diagnose(kept, image, 0, ['INFO'])
    diagnose(input, image, 3, ['REVIEW SVG'])
    diagnose(kept, out, 3, ['REVIEW PNG'])
    diagnose(input, out, 3, ['REVIEW SVG', 'REVIEW PNG'])
    diagnose(missing, out, 1, ['UNVERIFIED SVG', 'REVIEW PNG'])
    diagnose(input, input, 1, ['REVIEW SVG', 'UNVERIFIED PNG'])
    const resized = await require('sharp')(image).resize({width: 120}).png().toBuffer()
    await fs.writeFile(out, resized)
    diagnose(input, out, 3, ['REVIEW SVG', 'REVIEW PNG'])
    await fs.writeFile(out, resized.subarray(0, Math.floor(resized.length / 2)))
    diagnose(input, out, 1, ['REVIEW SVG', 'REVIEW PNG', 'UNVERIFIED PNG'])
    await fs.writeFile(out, 'broken')
    diagnose(input, out, 1, ['REVIEW SVG', 'UNVERIFIED PNG'])
    assert.equal(result.measured, 3)
    assert.deepEqual(result.pairs, [['1 R1','2 X']])
    await assert.rejects(renderPreview(input, out), {code: 'EEXIST'})
    console.log('PASS raster overlap and overwrite protection')
  } finally {
    for (const file of [input, out, fresh, kept, image]) await fs.rm(file, {force: true})
    await fs.rmdir(snapshot).catch(e => { if (e.code !== 'ENOENT') throw e })
    await fs.rmdir(tmp)
  }
}
rasterTest().catch(err => { console.error(err); process.exitCode = 1 })
