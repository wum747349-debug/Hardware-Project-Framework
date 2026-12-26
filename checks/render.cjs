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

function intersections(boxes) {
  const pairs = []
  boxes.forEach((a, i) => {
    for (const b of boxes.slice(i + 1)) {
      if (a.x < b.right && b.x < a.right && a.y < b.bottom && b.y < a.bottom) {
        pairs.push([a.name, b.name])
      }
    }
  })
  return pairs
}

async function renderPreview(input, output) {
  const sharp = require('sharp')
  if (!input || !output || !/\.png$/i.test(output)) throw Error('usage: render.cjs input.svg new.png')
  const source = await fs.readFile(input, 'utf8')
  trustedSheet(source)
  const raster = svg => sharp(Buffer.from(svg), {density: 144, limitInputPixels: 24e6})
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
  return {width: info.width, height: info.height, measured: boxes.length, pairs: intersections(boxes), issues}
}

module.exports = {trustedSheet, textLayers, intersections, renderPreview}
if (require.main === module) {
  renderPreview(...process.argv.slice(2)).then(({width, height, measured, pairs, issues}) => {
    console.log('INFO', width, height, 'text bounds', measured, 'inspect fonts, wires and final image')
    for (const pair of pairs) console.log('REVIEW text overlap', JSON.stringify(pair))
    for (const issue of issues) console.log('UNVERIFIED', issue)
  }).catch(e => { console.error('UNVERIFIED', e.message); process.exitCode = 1 })
}
