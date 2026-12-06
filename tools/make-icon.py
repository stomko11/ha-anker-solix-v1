"""Draws the integration icon (brand/icon.png, icon@2x.png, dark_*). Own design, not Anker's logo.
Run: .venv/bin/python tools/make-icon.py  (needs Pillow)"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "custom_components" / "anker_solix_v1" / "brand"
S = 2048  # draw large, scale down for smooth edges


def draw(body, bolt, cable) -> Image.Image:
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = S / 100
    # cable: down from the box, one half circle to the right, up to the plug
    w = int(5.5 * u)
    d.arc([34 * u - w / 2, 60 * u, 78 * u + w / 2, 98 * u], start=0, end=180, fill=cable, width=w)
    d.line([78 * u, 79 * u, 78 * u, 50 * u], fill=cable, width=w)
    # plug head and pins
    d.rounded_rectangle([71 * u, 38 * u, 85 * u, 52 * u], radius=3 * u, fill=cable)
    d.rectangle([73.5 * u, 31 * u, 76 * u, 38 * u], fill=cable)
    d.rectangle([80 * u, 31 * u, 82.5 * u, 38 * u], fill=cable)
    # wallbox body
    d.rounded_rectangle([8 * u, 4 * u, 60 * u, 82 * u], radius=11 * u, fill=body)
    # lightning bolt
    d.polygon([(39 * u, 16 * u), (20 * u, 47 * u), (33 * u, 47 * u), (28 * u, 70 * u),
               (49 * u, 37 * u), (36 * u, 37 * u), (42 * u, 16 * u)], fill=bolt)
    return im


def save(im: Image.Image, name: str) -> None:
    bbox = im.getbbox()
    im = im.crop(bbox)
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    for size, suffix in ((256, ""), (512, "@2x")):
        sq.resize((size, size), Image.LANCZOS).save(OUT / f"{name}{suffix}.png", optimize=True)


OUT.mkdir(exist_ok=True)
save(draw(body=(0, 160, 225, 255), bolt=(255, 255, 255, 255), cable=(55, 65, 80, 255)), "icon")
save(draw(body=(40, 185, 245, 255), bolt=(255, 255, 255, 255), cable=(200, 208, 220, 255)), "dark_icon")
print("written to", OUT)
