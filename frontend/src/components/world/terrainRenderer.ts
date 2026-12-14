type TerrainTile = {
  x: number
  y: number
  terrain: string
}

const COLORS: Record<string, string> = {
  water: '#344e5c',
  mountain: '#929087',
  plains: '#777d50',
  forest: '#354b38',
  desert: '#b3a078'
}

function noise(x: number, y: number) {
  let n = Math.imul(x + 1, 374761393)
        ^ Math.imul(y + 1, 668265263)

  n = Math.imul(n ^ (n >>> 13), 1274126177)

  return ((n ^ (n >>> 16)) >>> 0) / 4294967295
}

export function drawTerrain(
  ctx: CanvasRenderingContext2D,
  tiles: TerrainTile[],
  scale: number,
  detailed: boolean
) {
  for (const tile of tiles) {
    const x = tile.x * scale
    const y = tile.y * scale
    const n = noise(tile.x, tile.y)

    ctx.fillStyle = COLORS[tile.terrain] ?? '#55584e'
    ctx.fillRect(x, y, scale, scale)

    if (!detailed) continue

    ctx.save()
    ctx.translate(x, y)
    ctx.scale(scale / 12, scale / 12)

    ctx.fillStyle = n > .5
      ? 'rgba(255,255,255,.035)'
      : 'rgba(0,0,0,.045)'

    ctx.fillRect(0, 0, 12, 12)

    ctx.lineWidth = .65

    switch (tile.terrain) {
      case 'forest': {
        if (n > .35) {
          ctx.fillStyle = '#203528'
          ctx.beginPath()
          ctx.moveTo(6, 2)
          ctx.lineTo(10, 9)
          ctx.lineTo(2, 9)
          ctx.closePath()
          ctx.fill()

          ctx.fillStyle = '#68805a'
          ctx.fillRect(5.5, 9, 1, 2)
        }
        break
      }

      case 'mountain': {
        ctx.strokeStyle = '#55584f'
        ctx.beginPath()
        ctx.moveTo(1, 10)
        ctx.lineTo(6, 2)
        ctx.lineTo(11, 10)
        ctx.stroke()

        ctx.strokeStyle = '#d1cec0'
        ctx.beginPath()
        ctx.moveTo(4, 5)
        ctx.lineTo(6, 2)
        ctx.lineTo(8, 5)
        ctx.stroke()
        break
      }

      case 'water': {
        if (n > .55) {
          ctx.strokeStyle = '#7896a0'
          ctx.globalAlpha = .4
          ctx.beginPath()
          ctx.moveTo(2, 6)
          ctx.lineTo(10, 6)
          ctx.stroke()
        }
        break
      }

      case 'plains': {
        if (n > .6) {
          ctx.strokeStyle = '#a2a475'
          ctx.beginPath()
          ctx.moveTo(4, 8)
          ctx.lineTo(5, 5)
          ctx.moveTo(5, 8)
          ctx.lineTo(7, 6)
          ctx.stroke()
        }
        break
      }

      case 'desert': {
        ctx.fillStyle = '#877653'
        ctx.globalAlpha = .4
        ctx.fillRect(3, 4, 1, 1)
        ctx.fillRect(8, 9, 1, 1)
        break
      }
    }

    ctx.restore()
  }
}
