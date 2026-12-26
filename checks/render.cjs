// Raster proof for trusted local drawings. Never treat a clean screen as ERC.
'use strict'
const fs = require('node:fs/promises')

function trustedSheet(svg) {
  if (!/<svg\b/i.test(svg) ||
      /<!DOCTYPE|<!ENTITY|<\?xml-stylesheet|<(?:script|image|foreignObject)\b|@import|\bhref\s*=\s*["'](?!#)|url\s*\((?!\s*["']?#)/i.test(svg)) {
    throw Error('expected self-contained SVG without external resources')
  }
}

// Keep the original viewport, group transforms and inherited font properties.
// Only simple, flat text nodes can be screened. Render complex drawings for inspection.
function textLayers(svg) {
  const clean = svg.replace(/<!--[\s\S]*?-->/g, '')
  if (/<(?:style|defs|use|mask|clipPath|filter|tspan|textPath|symbol)\b|<\w+:|<!\[CDATA|<text\b[^>]*\/>/i.test(clean)) return []
  const parts = clean.match(/<text\b[^>]*>[^<]*<\/text>|<\/?(?:svg|g)\b[^>]*>/g) || []
  const labels = parts.filter(s => s.startsWith('<text'))
  if (labels.length > 160 || labels.length !== (clean.match(/<text\b/g) || []).length) return []
  return labels.map((label, i) => {
    let index = 0
    return {
      name: (i + 1) + ' ' + label.replace(/<[^>]*>/g, '').trim().slice(0, 80),
      svg: parts.filter(s => !s.startsWith('<text') || index++ === i).join('')
    }
  })
}

function intersections(boxes, nearby = []) {
  const pairs = []
  boxes.forEach((a, i) => {
    for (const b of boxes.slice(i + 1)) {
      if (a.x < b.right && b.x < a.right && a.y < b.bottom && b.y < a.bottom) {
        pairs.push([a.name, b.name])
      } else {
        // Separate labels can read as one token. Relative to ink height, never a fab limit.
        const gap = Math.max(a.x - b.right, b.x - a.right)
        const shared = Math.min(a.bottom, b.bottom) - Math.max(a.y, b.y)
        const height = Math.min(a.bottom - a.y, b.bottom - b.y)
        if (shared >= 0.75 * height && gap >= 0 && gap < height / 5) nearby.push([a.name, b.name])
      }
    }
  })
  return pairs
}

function raster(svg) {
  return require('sharp')(Buffer.from(svg), {density: 144, limitInputPixels: 24e6})
}

// Caller regenerates the reference from the current design, outside the delivery tree.
async function previewDiagnostics(fresh, delivered, png) {
  const a = await fs.stat(fresh, {bigint: true})
  const source = await fs.readFile(fresh, 'utf8')
  trustedSheet(source)
  const differences = [], errors = []
  try {
    const b = await fs.stat(delivered, {bigint: true})
    if (a.dev === b.dev && a.ino === b.ino) throw Error('need a separate regenerated SVG')
    const actual = await fs.readFile(delivered, 'utf8')
    if (source.replace(/\r\n/g, '\n') !== actual.replace(/\r\n/g, '\n')) {
      differences.push('SVG differs from regenerated drawing')
    }
  } catch (e) { errors.push('SVG: ' + e.message) }

  // The two delivery files can drift independently. Neither is the other's reference.
  if (png !== undefined) {
    try {
      const bytes = await fs.readFile(png)
      const expected = await raster(source).ensureAlpha().raw().toBuffer({resolveWithObject: true})
      const image = require('sharp')(bytes, {limitInputPixels: 24e6})
      const {format, width, height} = await image.metadata()
      if (format !== 'png') throw Error('expected PNG')
      const resized = width !== expected.info.width || height !== expected.info.height
      if (resized) differences.push('PNG differs from current rendering (dimensions)')
      // A readable header does not guarantee a complete image. Retain both findings.
      const pixels = await image.toColourspace('srgb').ensureAlpha().raw().toBuffer()
      if (!resized && !pixels.equals(expected.data)) differences.push('PNG differs from current rendering')
    } catch (e) { errors.push('PNG: ' + e.message) }
  }
  return {differences, errors}
}

// Keep the original null / difference / exception interface for programmatic callers.
async function checkPreview(fresh, delivered, png) {
  const {differences, errors} = await previewDiagnostics(fresh, delivered, png)
  if (errors.length) throw Error([...errors, ...differences].join('\n'))
  return differences.join('\n') || null
}

async function renderPreview(input, output, keepSource = false) {
  if (!input || !output || (!keepSource && !/\.png$/i.test(output))) {
    throw Error('usage: input.svg new.png or input.svg new-directory --keep-source')
  }
  const source = await fs.readFile(input, 'utf8')
  trustedSheet(source)
  if (keepSource) {
    const path = require('node:path')
    await fs.mkdir(output)
    await fs.writeFile(path.join(output, 'source.svg'), source, {flag: 'wx'})
    output = path.join(output, 'preview.png')
  }
  const {data, info} = await raster(source).png().toBuffer({resolveWithObject: true})
  await fs.writeFile(output, data, {flag: 'wx'})
  const boxes = [], issues = []
  const layers = textLayers(source)
  if (!layers.length) issues.push('no simple text inventory or unsupported SVG; inspect the image')
  for (const {name, svg} of layers) {
    try {
      const alpha = await raster(svg).ensureAlpha().extractChannel('alpha').raw().toBuffer()
      const {width, height} = info
      if (alpha.length !== width * height) throw Error('viewport mismatch')
      let x = width, y = height, right = 0, bottom = 0
      for (let p = 0; p < alpha.length; ++p) {
        if (!alpha[p]) continue
        const col = p % width, row = Math.floor(p / width)
        x = Math.min(x, col); right = Math.max(right, col + 1)
        y = Math.min(y, row); bottom = Math.max(bottom, row + 1)
      }
      if (!right) throw Error('invisible or outside viewport')
      if (!x || !y || right === width || bottom === height) issues.push(name + ' touches border')
      boxes.push({name, x, y, right, bottom})
    } catch (e) { issues.push(name + ' ' + e.message) }
  }
  const nearby = []
  const pairs = intersections(boxes, nearby)
  return {width: info.width, height: info.height, measured: boxes.length, pairs, nearby, issues}
}

module.exports = {trustedSheet, textLayers, intersections, renderPreview, checkPreview}
async function main(args) {
  if (args[0] === '--check') {
    if (args.length !== 3 && args.length !== 4) throw Error('usage: --check fresh.svg delivered.svg [delivered.png]')
    const {differences, errors} = await previewDiagnostics(...args.slice(1))
    for (const issue of differences) console.log('REVIEW', issue)
    for (const error of errors) console.error('UNVERIFIED', error)
    if (errors.length) process.exitCode = 1
    else if (differences.length) process.exitCode = 3
    else console.log('INFO supplied previews match regeneration')
    return
  }
  if (args.length > 3 || (args.length === 3 && args[2] !== '--keep-source')) {
    throw Error('usage: input.svg new.png or input.svg new-directory --keep-source')
  }
  const {width, height, measured, pairs, nearby, issues} = await renderPreview(args[0], args[1], args.length === 3)
  console.log('INFO', width, height, 'text bounds', measured, 'inspect fonts, wires and final image')
  for (const pair of pairs) console.log('REVIEW text overlap', JSON.stringify(pair))
  for (const pair of nearby) console.log('REVIEW adjacent labels may read as one', JSON.stringify(pair))
  for (const issue of issues) console.log('UNVERIFIED', issue)
}

if (require.main === module) {
  main(process.argv.slice(2)).catch(e => { console.error('UNVERIFIED', e.message); process.exitCode = 1 })
}
