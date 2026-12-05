import json
from pathlib import Path
import struct
import unittest
import zlib

ICONSET = Path(__file__).resolve().parents[1] / 'apps/ios/Working996/Assets.xcassets/AppIcon.appiconset'


def png_header_and_first_pixel(data):
    """Return (width, height, bit depth, colour type, first RGB pixel) using only the standard library."""
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    width, height, depth, colour = struct.unpack('>IIBB', data[16:26])
    position, compressed = 8, b''
    while position < len(data):
        length, kind = struct.unpack('>I4s', data[position:position + 8])
        if kind == b'IDAT':
            compressed += data[position + 8:position + 8 + length]
        position += 12 + length
    raw = zlib.decompress(compressed)
    # Byte 0 is the first row's filter type. For the first pixel of the first row every
    # PNG filter predicts zero, so bytes 1-3 are the pixel itself.
    return width, height, depth, colour, tuple(raw[1:4])


class AppIconTests(unittest.TestCase):
    def test_icon_is_an_opaque_1024_png_listed_in_the_catalog(self):
        width, height, depth, colour, _ = png_header_and_first_pixel((ICONSET / 'AppIcon.png').read_bytes())
        self.assertEqual((width, height, depth, colour), (1024, 1024, 8, 2), 'iOS wants 1024x1024 RGB without alpha')
        images = json.loads((ICONSET / 'Contents.json').read_text(encoding='utf-8'))['images']
        self.assertEqual([image['filename'] for image in images], ['AppIcon.png'])

    def test_icon_is_the_full_bleed_brand_gradient_not_the_old_letters(self):
        *_, corner = png_header_and_first_pixel((ICONSET / 'AppIcon.png').read_bytes())
        # The gradient starts at #4285f4 in the top-left corner; the old icon had a light margin there.
        for channel, expected in zip(corner, (0x42, 0x85, 0xf4)):
            self.assertLessEqual(abs(channel - expected), 12, f'corner {corner} should be the gradient start #4285f4')


if __name__ == '__main__':
    unittest.main()
