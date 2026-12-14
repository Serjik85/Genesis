import { useState } from 'react'

type Point = {
  x: number
  y: number
}

export function useAtlasCamera(size = 128) {
  const [zoom, setZoom] = useState(1)

  const [center, setCenter] = useState<Point>({
    x: size / 2,
    y: size / 2
  })

  const [following, setFollowing] = useState<string | null>(null)

  function clampCenter(point: Point, level: number) {
    const half = size / level / 2

    return {
      x: Math.max(half, Math.min(size - half, point.x)),
      y: Math.max(half, Math.min(size - half, point.y))
    }
  }

  function changeZoom(level: number) {
    const next = Math.max(1, Math.min(8, level))

    setZoom(next)
    setCenter(previous => clampCenter(previous, next))
  }

  function focus(point: Point, level = 4) {
    const next = Math.max(1, Math.min(8, level))

    setZoom(next)
    setCenter(clampCenter(point, next))
  }

  function pan(dx: number, dy: number) {
    setFollowing(null)

    setCenter(previous =>
      clampCenter({
        x: previous.x + dx,
        y: previous.y + dy
      }, zoom)
    )
  }

  function reset() {
    setFollowing(null)
    setZoom(1)
    setCenter({ x: size / 2, y: size / 2 })
  }

  const transform = {
    transformOrigin: '0 0',
    transform: `translate(${50 - center.x / size * zoom * 100}%, ${50 - center.y / size * zoom * 100}%) scale(${zoom})`
  }

  return {
    zoom,
    center,
    following,
    setFollowing,
    changeZoom,
    focus,
    pan,
    reset,
    transform
  }
}
