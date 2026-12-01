"""Read the equipment names and actor IDs from the player's verified 1.4.3 RomFS."""
import collections
import json
import re
import struct
import sys
from pathlib import Path


def messages(data):
    if data[:10] != b'MsgStdBn\xff\xfe' or data[12] != 1:
        raise ValueError("Unexpected equipment message format")
    sections = {}
    pos = 32
    while pos < len(data):
        name = data[pos:pos+4]
        size, = struct.unpack_from('<I', data, pos + 4)
        sections[name] = data[pos+16:pos+16+size]
        pos = (pos + 16 + size + 15) & ~15
    text, labels = sections[b'TXT2'], sections[b'LBL1']
    count, = struct.unpack_from('<I', text)
    offsets = (*struct.unpack_from(f'<{count}I', text, 4), len(text))
    groups, = struct.unpack_from('<I', labels)
    result = {}
    for group in range(groups):
        count, pos = struct.unpack_from('<II', labels, 4 + 8 * group)
        for _ in range(count):
            n = labels[pos]
            key = labels[pos+1:pos+1+n].decode('ascii')
            index, = struct.unpack_from('<I', labels, pos+1+n)
            pos += n + 5
            if key.endswith('_Name'):
                label = text[offsets[index]:offsets[index+1]].decode('utf-16-le').rstrip('\0')
                if label and label.isprintable():
                    result[key[:-5]] = label
    return result


def catalog(tree):
    sys.path.insert(0, str(tree / 'scripts'))
    from prepare_shader_seed import decoder, sarc
    source = tree / 'extracted/v143/romfs'
    index = {entry['path']: entry for entry in json.loads((source / 'index.json').read_bytes())['files']}
    with (source/'romfs.bin').open('rb') as image:
        def read(name):
            entry = index[name]
            image.seek(entry['offset'])
            return image.read(entry['size'])
        decode = decoder(None, read)
        name, = [name for name in index if re.fullmatch(r'Mals/USen\.Product\.\d+\.sarc\.zs', name)]
        labels = messages(sarc(decode(read(name)))['ActorMsg/PouchContent.msbt'])
    entries = []
    for path in index:
        match = re.fullmatch(r'Pack/Actor/(Weapon_(?:Sword|Lsword|Spear|Bow|Shield)_\d+|Armor_\d+_(?:Head|Upper|Lower))\.pack\.zs', path)
        if not match:
            continue
        actor = match[1]
        name = labels.get(actor)
        # Unique Master Sword variants have scripted acquisition and loss during the story.
        if name and 'master sword' not in name.casefold():
            entries.append((name, actor))
    duplicates = collections.Counter(name for name, _ in entries)
    return [(f'{name} ({actor})' if duplicates[name] > 1 else name, actor)
            for name, actor in sorted(entries, key=lambda pair: (pair[0].casefold(), pair[1]))]
