"""下屏纸色模型预览。

和 `packaging/android/Subscreen.java` 里的 `lit()` 是同一套公式的 Python 版：
纸的固有色 × 环境光 → 按层归一明度。改配色先在这里出图，别「构建→装机→进剧情」地试。

    python scripts/palette_preview.py --hue 105 --chroma 0.52 --out green.png

版式按 PanelView 的常量照抄，1280×960、1u = 2px。字体用系统的宋体/雅黑，
没有中文字体时文字会变成方块，但色块照常可看。
"""
import argparse
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 960
U = min(W, H) / 480.0

META_H, META_PAD, META_FONT = 57.5, 38.5, 13
PAGE_TOP, PAGE_SIDE, PAGE_BOTTOM = 16, 27, 17
PAGE_PAD_X, PAGE_PAD_TOP = 27, 22
SPEAKER_FONT, BODY_FONT, SECONDARY_FONT, PREV_FONT = 17, 23, 15, 14
BAR_H, BAR_FONT = 77, 13

ALBEDO = (250, 248, 243)
ANCHOR_SATURATION = 0.60
LUM = (0.2126, 0.7152, 0.0722)


def hsl(h, s, l):
    h = (h % 360) / 360.0
    s = max(0.0, min(1.0, s))
    l = max(0.0, min(1.0, l))
    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q

    def ch(t):
        t = (t % 1.0 + 1.0) % 1.0
        if t < 1 / 6:
            v = p + (q - p) * 6 * t
        elif t < 0.5:
            v = q
        elif t < 2 / 3:
            v = p + (q - p) * (2 / 3 - t) * 6
        else:
            v = p
        return max(0.0, min(1.0, v))
    return ch(h + 1 / 3), ch(h), ch(h - 1 / 3)


def to_linear(v):
    v = v / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def encode(v):
    v = max(0.0, min(1.0, v))
    v = v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
    return int(round(v * 255))


def lit(hue, chroma, target):
    """纸的固有色乘一盏环境光，再把相对亮度拉到 target。"""
    pure = hsl(hue, ANCHOR_SATURATION, 0.5)
    channel = [to_linear(ALBEDO[i]) * (1 - chroma * (1 - to_linear(pure[i] * 255)))
               for i in range(3)]
    y = sum(LUM[i] * channel[i] for i in range(3))
    scale = target / y if y > 1e-6 else 1.0
    return tuple(encode(c * scale) for c in channel)


def rel_lum(c):
    return sum(LUM[i] * to_linear(c[i]) for i in range(3))


def fit_contrast(hue, sat, background, target):
    """沿 HSL 明度找一档刚好达到 target 对比度的颜色（和 Java 侧同一套）。"""
    bg = rel_lum(background)
    best = (0, 0, 0)
    for step in range(91):
        l = 0.92 - step * 0.01
        if l < 0.04:
            break
        c = tuple(encode(v) for v in hsl(hue, sat, l))
        ratio = (max(rel_lum(c), bg) + 0.05) / (min(rel_lum(c), bg) + 0.05)
        best = c
        if ratio >= target:
            return c
    return best


def palette(hue, scene_chroma):
    t = max(0.0, min(1.0, (scene_chroma - 0.18) / 0.35))
    c = 0.030 + 0.045 * t
    d = 0.140 + 0.080 * t
    return dict(
        paper=lit(hue, d, 0.735), paper2=lit(hue, d * 1.25, 0.665),
        sheet=lit(hue, c, 0.885), sheet2=lit(hue, c * 1.30, 0.855),
        sheet_edge=lit(hue, d * 1.15, 0.780),
        line=lit(hue, d * 0.95, 0.640), bar=lit(hue, d * 0.80, 0.800),
        bar_edge=lit(hue, d * 1.15, 0.700),
        selected=lit(hue, d * 1.55, 0.845),
        ink=fit_contrast(hue, 0.05, lit(hue, c, 0.885), 8.0),
        muted=fit_contrast(hue, 0.10, lit(hue, c, 0.885), 5.0),
        accent=fit_contrast(hue, 0.38, lit(hue, c, 0.885), 4.8),
    )


def font(size, serif=False):
    path = "C:/Windows/Fonts/simsun.ttc" if serif else "C:/Windows/Fonts/msyh.ttc"
    try:
        return ImageFont.truetype(path, int(round(size * U)))
    except OSError:
        return ImageFont.load_default()


def vgrad(size, top, bottom):
    img = Image.new("RGB", size)
    d = ImageDraw.Draw(img)
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        d.line([(0, y), (size[0], y)],
               fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return img


def render(p):
    img = Image.new("RGB", (W, H))
    img.paste(vgrad((W, H), p["paper"], p["paper2"]), (0, 0))
    d = ImageDraw.Draw(img, "RGBA")

    meta_h = META_H * U
    d.text((META_PAD * U, meta_h * 0.30), "第一章", font=font(META_FONT), fill=p["muted"])
    d.text((W - META_PAD * U - 150 * U, meta_h * 0.30), "4月14日", font=font(META_FONT),
           fill=p["muted"])
    d.line([(META_PAD * U, meta_h), (W - META_PAD * U, meta_h)], fill=p["line"])

    box = [PAGE_SIDE * U, meta_h + PAGE_TOP * U, W - PAGE_SIDE * U, H - BAR_H * U - PAGE_BOTTOM * U]
    d.rectangle([box[0] + 2 * U, box[3], box[2] + 3 * U, box[3] + 7 * U], fill=(0, 0, 0, 45))
    img.paste(vgrad((int(box[2] - box[0]), int(box[3] - box[1])), p["sheet"], p["sheet2"]),
              (int(box[0]), int(box[1])))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle(box, outline=p["sheet_edge"], width=max(1, int(U / 2)))
    d.line([(box[0], box[1]), (box[2], box[1])], fill=p["sheet"], width=max(1, int(U)))

    left, right = box[0] + PAGE_PAD_X * U, box[2] - PAGE_PAD_X * U
    top = box[1] + PAGE_PAD_TOP * U
    d.text((left + 4 * U, top), "朋也", font=font(SPEAKER_FONT, True), fill=p["accent"])
    d.text((right - 90 * U, top), "▷ 重听", font=font(13), fill=p["accent"])
    body = top + SPEAKER_FONT * U * 1.45 + 17 * U
    d.text((left, body), "（这样算来，一年我能省下不知多少时间…）",
           font=font(BODY_FONT, True), fill=p["ink"])
    d.text((left, body + BODY_FONT * U * 1.68),
           "（すると、一年でどれぐらい、俺は時間を得することになるんだ…）",
           font=font(SECONDARY_FONT, True), fill=p["muted"])

    prev = box[3] - PREV_FONT * U * 2.6
    d.line([(left, prev), (right, prev)], fill=p["line"], width=max(1, int(U / 2)))
    d.text((left, box[3] - 28 * U), "上一句 · 朋也｜（一天，２０分钟…）",
           font=font(PREV_FONT, True), fill=p["muted"])

    bar_top = H - BAR_H * U
    d.rectangle([0, bar_top, W, H], fill=p["bar"])
    d.line([(0, bar_top), (W, bar_top)], fill=p["bar_edge"], width=max(1, int(U / 2)))
    cell = W / 5.0
    for i, label in enumerate(["历史", "自动", "快进", "存读档", "菜单"]):
        if i:
            d.line([(i * cell, bar_top + 26 * U), (i * cell, H - 26 * U)], fill=p["bar_edge"])
        cxx = i * cell + cell / 2
        d.rectangle([cxx - 10 * U, bar_top + 16 * U, cxx + 10 * U, bar_top + 36 * U],
                    outline=p["ink"], width=max(1, int(U * 1.4)))
        tw = d.textlength(label, font=font(BAR_FONT))
        d.text((cxx - tw / 2, H - 34 * U), label, font=font(BAR_FONT), fill=p["ink"])
    return img


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hue", type=float, default=105)
    parser.add_argument("--chroma", type=float, default=0.52,
                        help="场景本色浓度（最浓两成像素的平均饱和度），0..1")
    parser.add_argument("--out", default="palette.png")
    args = parser.parse_args()
    p = palette(args.hue, args.chroma)
    print(" ".join("%s=#%02X%02X%02X" % (k, *v) for k, v in p.items()))
    render(p).save(args.out)
