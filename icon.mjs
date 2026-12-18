import { readFileSync, writeFileSync } from 'node:fs'
import { Resvg } from '@resvg/resvg-js'
import pngToIco from 'png-to-ico'
const svg = readFileSync('src/mark.svg')
const icons = [16, 24, 32, 48, 64, 128, 256].map((width) =>
  new Resvg(svg, { fitTo: { mode: 'width', value: width } }).render().asPng(),
)
writeFileSync('dist/FileMind.ico', await pngToIco(icons))
