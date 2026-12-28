import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from check_empty_space import advice, frame, measure, read_png  # noqa: E402

WHITE, BLACK, FAINT = b"\xff\xff\xff", b"\x00\x00\x00", b"\xee\xee\xee"


def png(rows, filters=None):
    """A picture from rows of RGB pixels; `filters` chooses the PNG filter of each row."""
    lines, above, out = [b"".join(row) for row in rows], bytes(3 * len(rows[0])), b""
    for y, line in enumerate(lines):
        way = (filters or [0])[y % len(filters or [0])]

        def guess(i):
            left, up = line[i - 3] if i > 2 else 0, above[i]
            corner = above[i - 3] if i > 2 else 0
            paeth = min((left, up, corner), key=lambda v: abs(left + up - corner - v))
            return (0, left, up, (left + up) // 2, paeth)[way]
        out += bytes([way]) + bytes((b - guess(i)) & 255 for i, b in enumerate(line))
        above = line
    header = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0)
    parts = ((b"IHDR", header), (b"IDAT", zlib.compress(out)), (b"IEND", b""))
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)) for kind, data in parts)


def picture(width, height, *boxes, color=BLACK):
    rows = [[WHITE] * width for _ in range(height)]
    for left, top, right, bottom in boxes:
        for y in range(top, bottom):
            rows[y][left:right] = [color] * (right - left)
    return rows


class EmptySpaceTest(unittest.TestCase):
    def test_reads_every_png_filter(self):
        rows = [[bytes(((x * 40 + y) % 256, (x * y * 7) % 256, 255 - x)) for x in range(9)] for y in range(10)]
        image = read_png(png(rows, [0, 1, 2, 3, 4]))
        self.assertEqual([[image.pixel(x, y) for x in range(9)] for y in range(10)], rows)
        with self.assertRaises(ValueError):
            read_png(b"GIF")

    def test_measures_what_stays_empty(self):
        image = read_png(png(picture(100, 100, (0, 0, 60, 50))))
        space = measure(image, (0, 0, 100, 100))
        self.assertEqual((round(space.across, 2), round(space.down, 2), space.band), (0.4, 0.5, 0))
        self.assertIsNone(measure(read_png(png(picture(20, 20))), (0, 0, 20, 20)))
        faint = read_png(png(picture(20, 20, (0, 0, 20, 1), color=FAINT)))
        self.assertIsNone(measure(faint, (0, 0, 20, 20)))  # gridlines are no content

    def test_band_below_a_line_ignores_the_axis_labels(self):
        image = read_png(png(picture(100, 100, (20, 5, 100, 15), (0, 50, 8, 55), (20, 60, 100, 62), (20, 95, 100, 100))))
        self.assertAlmostEqual(measure(image, (0, 0, 100, 100)).band, 0.8)

    def test_advice_follows_the_kind_of_visual(self):
        image = read_png(png(picture(100, 100, (40, 0, 60, 50))))
        space, position = measure(image, (0, 0, 100, 100)), {"width": 400, "height": 250}
        self.assertEqual(len(advice("columnChart", position, space, 0.25)), 2)
        self.assertIn("76 px", advice("donutChart", position, space, 0.25)[0])
        self.assertEqual(len(advice("donutChart", position, space, 0.25)), 1)  # round: only the height
        self.assertIn("--fill", advice("tableEx", position, space, 0.25)[0])
        self.assertEqual(advice("columnChart", position, space, 0.9), [])

    def test_frame_in_the_picture(self):
        image = read_png(png(picture(220, 170)))
        page = {"width": 400, "height": 200}  # half size, in the middle of the height
        self.assertEqual(frame({"x": 100, "y": 0, "width": 200, "height": 100}, page, image, False), (63, 57, 157, 82))
        self.assertIsNone(frame({"x": 100, "y": 150, "width": 200, "height": 400}, page, image, False))


if __name__ == "__main__":
    unittest.main()
