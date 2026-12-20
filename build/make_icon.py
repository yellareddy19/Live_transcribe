"""Draw assets/lockline.ico (run once; needs Pillow)."""
import os
from PIL import Image, ImageDraw, ImageFont

here = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(here, "..", "assets", "lockline.ico")
S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, S - 8, S - 8), radius=52, fill=(30, 30, 30, 255),
                    outline=(69, 69, 69, 255), width=6)
try:
    font = ImageFont.truetype("seguisb.ttf", 150)
except OSError:
    font = ImageFont.load_default()
d.text((S // 2, 104), "L", font=font, fill=(255, 255, 255, 255), anchor="mm")
d.rounded_rectangle((52, 178, 204, 194), radius=8, fill=(124, 200, 255, 255))   # caption line
d.rounded_rectangle((52, 208, 160, 222), radius=7, fill=(207, 207, 207, 255))
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote", os.path.normpath(out))
