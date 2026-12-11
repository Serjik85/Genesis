"""Generation v1: stable hashes and integer interpolation, independent of Python RNG."""

from hashlib import sha256

COSTS = {"water": 0, "mountain": 0, "plains": 1, "forest": 2, "desert": 2}
CHUNK_SIZE = 16
PERCEPTION = 3


def noise(seed, x, y, scale, channel):
    gx, rx = divmod(x, scale)
    gy, ry = divmod(y, scale)

    def sample(a, b):
        return int.from_bytes(sha256(f"v1:{seed}:{channel}:{a}:{b}".encode()).digest()[:2], "big")

    top = sample(gx, gy) * (scale - rx) + sample(gx + 1, gy) * rx
    bottom = sample(gx, gy + 1) * (scale - rx) + sample(gx + 1, gy + 1) * rx
    return (top * (scale - ry) + bottom * ry) // (scale * scale)


def tile(world, x, y):
    # A documented shared, passable spawn clearing; no inhabitants or settlements.
    if abs(x - world["width"] // 2) <= 3 and abs(y - world["height"] // 2) <= 3:
        kind = "plains"
    else:
        elevation = noise(world["seed"], x, y, 12, "height")
        moisture = noise(world["seed"], x, y, 9, "moisture")
        kind = (
            "water"
            if elevation < 23000
            else "mountain"
            if elevation > 49000
            else "forest"
            if moisture > 37000
            else "desert"
            if moisture < 24000
            else "plains"
        )
    return {
        "x": x,
        "y": y,
        "terrain": kind,
        "move_cost": COSTS[kind],
        "passable": COSTS[kind] > 0,
        "region": f"{x // CHUNK_SIZE}:{y // CHUNK_SIZE}",
    }


def surroundings(world, x, y):
    return [
        tile(world, tx, ty)
        for ty in range(max(0, y - PERCEPTION), min(world["height"], y + PERCEPTION + 1))
        for tx in range(max(0, x - PERCEPTION), min(world["width"], x + PERCEPTION + 1))
    ]
