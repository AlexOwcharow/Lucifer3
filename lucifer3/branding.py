"""One icon shared by the desktop header and macOS bundle."""
from PIL import Image, ImageDraw, ImageFont


def app_icon():
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((20, 20, 1004, 1004), radius=225, fill="#171a24")
    draw.polygon([(230, 700), (250, 450), (420, 270), (440, 100), (640, 340),
                  (720, 220), (820, 480), (790, 750), (640, 900), (390, 900)], fill="#df536b")
    draw.polygon([(365, 770), (415, 550), (530, 440), (665, 650), (670, 830), (500, 920)], fill="#ffac84")
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 330)
    except OSError:
        font = ImageFont.load_default(size=330)
    draw.text((515, 715), "3", font=font, fill="#171a24", anchor="mm")
    return im
