"""Build the TotK 1.4.3 cheat table privately from the verified game and pinned definitions."""
import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

BUILD_ID = "277178B7DBA1B6D4"
PACK_SHA = "fb9216dff9f3bc386189cb9258f69ec57b6b758b206c5feae438a89ab0aaf386"
# Stable preference identifiers. A display-only map code never marks a quest completed.
FEATURES = {
    1: "Infinite health", 2: "Infinite stamina", 4: "Infinite battery",
    5: "Infinite horse stamina", 8: "Ignore gloom damage", 9: "Instant companion skills",
    16: "Attack damage ×100", 22: "Movement speed ×2", 26: "Higher jumps",
    30: "Free shopping", 31: "Infinite equipment durability", 32: "Infinite arrows",
    33: "Infinite Zonai devices", 36: "Infinite food buff timer",
    38: "Show shrine and cave locations", 39: "Show Korok locations", 41: "Show skyview towers",
}
PAGE = 0x4000
FLAGS = 0x3000  # private data page beyond the signed game image
PUSH_X16, POP_X16 = 0xf81f0ff0, 0xf84107f0


def offset(value, bits):
    if value % 4 or not -(1 << (bits - 1)) <= value // 4 < 1 << (bits - 1):
        raise ValueError(f"Branch displacement outside ARM64 range: {value}")
    return value // 4 & ((1 << bits) - 1)


def jump(pc, target):
    return 0x14000000 | offset(target - pc, 26)


def signed(value, width):
    sign = 1 << (width - 1)
    return (value ^ sign) - sign


def relocate(pc, word, site, is_relative):
    """Expand a guest branch that can no longer reach its destination from the extra page."""
    if not is_relative(word) or word == 0xd65f03c0:  # RET uses LR
        return [word]
    if word & 0xfc000000 == 0x14000000:
        return [jump(pc, site + 4 * signed(word & 0x3ffffff, 26))]
    family = word & 0x7e000000
    if family in (0x34000000, 0x36000000) or word & 0xff000010 == 0x54000000:
        bits = 14 if family == 0x36000000 else 19
        mask = (1 << bits) - 1
        target = site + signed((word >> 5) & mask, bits) * 4
        skip = (word & ~(mask << 5)) | (2 << 5)
        skip ^= 1 if word & 0xff000010 == 0x54000000 else 1 << 24
        return [skip, jump(pc + 4, target)]
    raise ValueError(f"Cannot move PC-relative instruction at {site:#x}")


def compile_table(toolchain, exefs, rewritten, pack, dest):
    expected = json.loads((toolchain / 'tools/data/expected-v1.4.3.json').read_text())
    for name, digest in expected['exefs_sha256'].items():
        with (exefs / name).open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
                raise ValueError(f"Unexpected TotK module: {name}")
    sys.path.insert(0, str(toolchain / 'tools'))
    import cheats  # pinned TotK Recomp NSO loader, instruction lifter and patch classifier
    game = cheats.Main(exefs / 'main')
    if cheats.build_id(exefs / 'main') != BUILD_ID or hashlib.sha256(pack.read_bytes()).hexdigest() != PACK_SHA:
        raise ValueError("Unexpected game build or cheat definition revision")
    image = rewritten.read_bytes()
    if hashlib.sha256(image).hexdigest() != expected['rewritten_sha256']['main.patched.bin']:
        raise ValueError("Unexpected Apple silicon rewrite")
    data = (len(image) + PAGE - 1) & -PAGE
    begin = data + PAGE
    words, sites, seen = [], {}, set()
    for c in cheats.parse(pack.read_text(), 'Longshot'):
        number = re.match(r'^№\s*(\d+)\.', c.name)
        if not number or (ident := int(number[1])) not in FEATURES:
            continue
        cheats.classify(game, c)
        if ident in seen or c.kind not in ('key', 'code') or not c.sites:
            raise ValueError(f"Invalid patch definition {ident}")
        seen.add(ident)
        replacements = dict(c.sites)
        if ident == 38:
            # Decide once at each function entry. Toggling between its prologue and
            # second instruction must never return with an unbalanced guest stack.
            for entry in sorted(c.sites):
                if entry not in replacements:
                    continue
                if replacements[entry] != [0x52800020] or replacements.pop(entry + 4, None) != [cheats.RET]:
                    raise ValueError("Unexpected map visibility function")
                replacements[entry] = [0x52800020, cheats.RET]
        for site, body in sorted(replacements.items()):
            original = game.word(site)
            if site in sites or struct.unpack_from('<I', image, site)[0] != original:
                raise ValueError(f"Site already rewritten: {site:#x}")
            if ident == 1:  # retain the original in-cave guard around the health store
                writes = {}
                for operation in cheats.ops(c.words):
                    writes.update(cheats.code_writes(game, operation))
                kind, target = cheats.branch(writes[site], site)
                body = cheats.cave_body(writes, {a for a in writes if game.word(a) == 0}, target, site + 4, kind == 'bl')
                if len(body) != 4 or not cheats.skip_store(body, 1):
                    raise ValueError("Health guard changed")
            elif ident == 16:
                # The pack's damage scalar lives in S8. 100 is outside FMOV-immediate's range.
                if body != [0x1e27d008]:
                    raise ValueError("Unrecognised damage scalar")
                body = [0x1e273008, 0x1e282908, 0x1e282908]  # 25 + 25; 50 + 50
            pc = begin + len(words) * 4
            sites[site] = (original, jump(site, pc))
            # The flags live in the preceding 16 KB page. ADRP uses architectural 4 KB pages.
            flag_addr = data + FLAGS + ident
            pages = ((flag_addr >> 12) - ((pc + 4) >> 12)) & 0x1fffff
            adrp = 0x90000010 | (pages & 3) << 29 | (pages >> 2) << 5
            ldrb = 0x39400210 | (flag_addr & 0xfff) << 10
            on = []
            for i, word in enumerate(body):
                if ident == 1 and i == 1:  # local CBZ skips one unexpanded store
                    on.append(word)
                else:
                    on.extend(relocate(pc + 20 + len(on)*4, word, site, cheats.pc_relative))
            normal = pc + 24 + len(on)*4
            words.extend([PUSH_X16, adrp, ldrb, 0x34000010 | offset(normal - (pc + 12), 19) << 5, POP_X16])
            words.extend(on)
            words.append(jump(normal - 4, site + 4))
            words.append(POP_X16)
            words.extend(relocate(normal + 4, original, site, cheats.pc_relative))
            words.append(jump(begin + len(words)*4, site + 4))
    if seen != set(FEATURES) or len(words)*4 > PAGE:
        raise ValueError("Incomplete or oversized cheat table")
    # Match the 1.4.3 scalar GameData reader only after it finds a valid entry.
    # X8 is the value address, W2 the requested hash. Keep the saved balance and quest flags intact.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/mac'))
    from gd_names import murmur3
    wallet = murmur3(b'PlayerStatus.CurrentRupee')
    ident, site = 80, 0x61feac
    original = game.word(site)
    if original != 0xb9400108 or struct.unpack_from('<I', image, site)[0] != original:
        raise ValueError("Unexpected 1.4.3 GameData integer reader")
    pc = begin + len(words) * 4
    sites[site] = (original, jump(site, pc))
    flag_addr = data + FLAGS + ident
    pages = ((flag_addr >> 12) - ((pc + 4) >> 12)) & 0x1fffff
    # Save X16, read the switch, then compare the hash using EOR so NZCV stays intact.
    words.extend([PUSH_X16, 0x90000010 | (pages & 3) << 29 | (pages >> 2) << 5,
                  0x39400210 | (flag_addr & 0xfff) << 10, 0x34000130,
                  0x52800010 | (wallet & 0xffff) << 5, 0x72a00010 | (wallet >> 16) << 5,
                  0x4a020210, 0x350000b0, POP_X16,
                  0x52800008 | (999999 & 0xffff) << 5, 0x72a00008 | (999999 >> 16) << 5,
                  jump(pc + 44, site + 4), POP_X16, original, jump(pc + 56, site + 4)])
    if len(words) * 4 > PAGE:
        raise ValueError("TotK cheat table exceeds one page")
    features = dict(sorted({**FEATURES, 17: "Multi-jump", ident: "Full wallet"}.items()))
    table = [f'#define LS_IMAGE_SIZE {len(image)}u', f'#define LS_FIRST_FLAG {FLAGS}u',
             'static const uint32_t ls_words[] = {', *[f'  0x{x:08x},' for x in words], '};',
             'static const struct { uint32_t offset, original, branch; } ls_sites[] = {',
             *[f'  {{0x{k:x}, 0x{v[0]:08x}, 0x{v[1]:08x}}},' for k,v in sites.items()], '};',
             'static const struct { unsigned id; const char *name; } ls_features[] = {',
             *[f'  {{{i}, "{name}"}},' for i,name in features.items()], '};']
    # Validate the game function used by the equipment menu in both images before exposing it.
    create = 0x599670
    entry = (0xa9ba7bfd, 0xa9016ffc, 0x910003fd, 0xa90267fa, 0xa9035ff8, 0xa90457f6, 0xa9054ff4)
    if entry != tuple(game.word(create + i*4) for i in range(len(entry))) or struct.unpack_from('<7I', image, create) != entry:
        raise ValueError("Unexpected 1.4.3 actor creation function")
    layer_query = 0x401ad0
    for address, word in ((layer_query, 0xd10183ff), (layer_query + 4, 0xa9037bfd), (0x2004428, 0x978ff5aa)):
        if game.word(address) != word or struct.unpack_from('<I', image, address)[0] != word:
            raise ValueError("Unexpected 1.4.3 map layer query")
    table.append(f'#define LS_CALC_MAP_LAYER {layer_query}u')
    from equipment import catalog
    gear = catalog(rewritten.parents[2])
    if not gear:
        raise ValueError("No named equipment in the verified game data")
    table.extend([f'#define LS_REQUEST_CREATE {create}u',
                  'static const struct { const char *label, *actor; } ls_gear[] = {',
                  *[f'  {{{json.dumps(label, ensure_ascii=False)}, {json.dumps(actor)}}},' for label, actor in gear], '};'])
    result = '\n'.join(table) + '\n'
    if not dest.exists() or result != dest.read_text():
        dest.write_text(result)
    print(f"Verified {BUILD_ID}, {len(features)} cheats, {len(sites)} guarded sites.")


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    for name in ('toolchain', 'exefs', 'rewritten', 'pack', 'dest'):
        args.add_argument(name, type=Path)
    compile_table(**vars(args.parse_args()))
