"""Build the three revealed map layers and dungeon floor images from the local 1.4.3 RomFS."""
from functools import lru_cache
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

LAYERS = {'G': 'Ground', 'S': 'Sky', 'U': 'Depths'}
TILE = re.compile(r'UI/Map/MainField/([GSU])_(\d\d)-(\d\d)_02((?:_[TFAB]+)*)\.bntx\.zs')
FLOOR = re.compile(r'UI/Map/LargeDungeon/(LargeDungeon[A-Za-z]+_B?\d+F)\.bntx\.zs')


def build(tree, output):
    sys.path.insert(0, str(tree / 'scripts'))
    from prepare_shader_seed import decoder
    from botw_playstation_icons import textures, gob_address

    rom = tree / 'extracted/v143/romfs'
    index = {e['path']: e for e in json.loads((rom/'index.json').read_bytes())['files']}
    tiles, floors = {}, {}
    for path in index:
        tile, floor = TILE.fullmatch(path), FLOOR.fullmatch(path)
        if floor:
            floors[floor[1]] = path
        if not tile:
            continue
        layer, col, row, variant = tile.groups()
        if 'F' in variant:
            continue
        name = f'{LAYERS[layer]}-{int(col)}-{int(row)}'
        rank = (variant.count('_'), variant.count('T'), variant.count('A'))
        if name not in tiles or rank > tiles[name][0]:
            tiles[name] = (rank, path)
    expected = {f'{layer}-{x}-{y}' for layer in LAYERS.values() for x in range(12) for y in range(10)}
    if tiles.keys() != expected or len(floors) != 22:
        raise ValueError('The 1.4.3 map tile or dungeon floor collection is incomplete')

    @lru_cache(maxsize=8)
    def block_order(cols, rows, height):
        return [gob_address(x, y, cols, 16, height) for y in range(rows) for x in range(cols)]

    output.mkdir(parents=True, exist_ok=True)
    with (rom/'romfs.bin').open('rb') as image, tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        def read(path):
            entry = index[path]
            image.seek(entry['offset'])
            return image.read(entry['size'])
        decode = decoder(None, read)
        for name, path in {**{k: v[1] for k, v in tiles.items()}, **floors}.items():
            data = decode(read(path))
            texture, = textures(data).values()
            block = {0x3406: 8, 0x2d06: 4}[texture.format]
            cols = (texture.width + block - 1) // block
            rows = (texture.height + block - 1) // block
            start = texture.offset
            source = data[start:start + texture.image_size]
            linear = b''.join(source[i:i+16] for i in block_order(cols, rows, texture.block_height))
            if len(linear) != cols * rows * 16:
                raise ValueError(f'Truncated map texture: {path}')
            with (tmp/f'{name}.astc').open('wb') as f:
                f.write(struct.pack('<IBBB', 0x5ca1ab13, block, block, 1))
                for dim in (texture.width, texture.height, 1):
                    f.write(dim.to_bytes(3, 'little'))
                f.write(linear)
        helper = tmp/'map-images'
        subprocess.run(['xcrun', 'clang', '-O2', '-fobjc-arc', '-Wall', '-Wextra', '-Werror',
                        Path(__file__).with_name('map_images.m'), '-framework', 'Foundation', '-framework', 'CoreGraphics',
                        '-framework', 'ImageIO', '-o', helper], check=True)
        subprocess.run([helper, tmp, output], check=True)


if __name__ == '__main__':
    build(Path(sys.argv[1]), Path(sys.argv[2]))
