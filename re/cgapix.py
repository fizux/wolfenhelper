"""Convert the game's 16,384-byte CGA screen dumps (TITLEPIX, ESCPIX1, ESCPIX2) to PNG.

Layout is raw CGA mode 4 video memory: 320x200, 2 bits per pixel, even scan lines at offset 0
and odd scan lines at offset 0x2000.

    cgapix.py TITLEPIX out.png [palette]      palette: 0 = green/red/brown, 1 = cyan/magenta/white
"""
import sys
from PIL import Image

PALETTES = {0: [(0, 0, 0), (85, 255, 85), (255, 85, 85), (255, 255, 85)],
            1: [(0, 0, 0), (85, 255, 255), (255, 85, 255), (255, 255, 255)]}


def decode(data, palette=1):
    im = Image.new('RGB', (320, 200))
    px = im.load()
    pal = PALETTES[palette]
    for y in range(200):
        base = (0x2000 if y & 1 else 0) + (y >> 1) * 80
        for xb in range(80):
            b = data[base + xb]
            for k in range(4):
                px[xb * 4 + k, y] = pal[(b >> (6 - 2 * k)) & 3]
    return im


if __name__ == '__main__':
    pal = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    im = decode(open(sys.argv[1], 'rb').read(), pal)
    im.resize((960, 720), Image.NEAREST).save(sys.argv[2])   # 3x wide, 3.6x tall = 4:3 on square pixels
