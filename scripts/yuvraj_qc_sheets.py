from pathlib import Path
from PIL import Image, ImageDraw

root = Path("E:/ONE-SUITE/data/youtube/origin_to_ovation/missions/yuvraj-singh-2026-11-28")
out = root / "runtime/qc-sheets"
out.mkdir(exist_ok=True)
files = sorted((root / "production/master-v1/images").glob("P*.png"))
for start in range(0, len(files), 12):
    sheet = Image.new("RGB", (1600, 1000), "#222222")
    draw = ImageDraw.Draw(sheet)
    for i, path in enumerate(files[start:start+12]):
        im = Image.open(path).convert("RGB")
        im.thumbnail((390, 225))
        x, y = (i % 4)*400, (i//4)*330
        sheet.paste(im, (x,y+25))
        draw.text((x+10,y+5), path.stem, fill="white")
    sheet.save(out / f"sheet-{start//12+1}.jpg")
print(out)
