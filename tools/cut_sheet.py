"""Готовит картинки темы листа Tidy (assets/sheet/) из картинок Gemini.

Запуск: python3 -I cut_sheet.py <папка_с_картинками> <папка_вывода>

Ждёт в папке: header.jpg (шапка в чёрной рамке), sheet7.jpg (лист 7: рамка характеристики,
рамка уровня, разделитель), ability.jpg (одиночная рамка характеристики), divider.jpg
(одиночный разделитель), sheet8.jpg (лист 8: пять монет и звезда), а также gem-action.png из assets HUD.
Белый фон и белую дыру в рамках убираем «мягко»: прозрачность по белизне пикселя, цвет края
восстанавливаем (иначе по краю остаётся белая кайма). Дыру в значках заливаем тёмным —
на значках Tidy поверх рамки стоят числа.
"""
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

SRC, OUT = sys.argv[1], sys.argv[2]
GEM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "gem-action.png")
os.makedirs(OUT, exist_ok=True)


def rgb(name):
    return np.asarray(Image.open(os.path.join(SRC, name)).convert("RGB")).astype(np.float32)


def soft_alpha(a, lo=200.0, hi=246.0):
    """RGBA из картинки на белом: чем белее пиксель, тем прозрачнее; цвет края без белой каймы."""
    m = a.min(axis=2)
    alpha = np.clip((hi - m) / (hi - lo), 0, 1)
    out = np.zeros(a.shape[:2] + (4,), np.float32)
    safe = np.maximum(alpha, 1e-3)[..., None]
    out[..., :3] = np.clip((a - (1 - alpha[..., None]) * 255.0) / safe, 0, 255)
    out[..., 3] = alpha * 255
    return out


def bbox(mask, pad=4):
    ys, xs = np.where(mask)
    return max(0, ys.min() - pad), ys.max() + 1 + pad, max(0, xs.min() - pad), xs.max() + 1 + pad


def fill_hole(rgba, colors=((39, 36, 45), (9, 8, 11))):
    """Заливает прозрачную середину рамки (не связанную с краем картинки) тёмным радиальным градиентом."""
    clear = rgba[..., 3] < 128
    lab, n = ndi.label(clear)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    hole = np.isin(lab, [i for i in range(1, n + 1) if i not in border])
    hole = ndi.binary_dilation(hole, iterations=3)
    H, W = hole.shape
    yy, xx = np.mgrid[0:H, 0:W]
    ys, xs = np.where(hole)
    cy, cx = ys.mean() - (ys.max() - ys.min()) * 0.1, xs.mean()
    r = np.hypot(yy - cy, xx - cx) / max(1, (ys.max() - ys.min()) * 0.6)
    t = np.clip(r, 0, 1)[..., None]
    grad = np.array(colors[0]) * (1 - t) + np.array(colors[1]) * t
    under = np.zeros_like(rgba)
    under[..., :3] = grad
    under[..., 3] = hole * 255
    # рамка поверх заливки (обычное наложение по альфе)
    fa = rgba[..., 3:4] / 255.0
    out = under.copy()
    out[..., :3] = rgba[..., :3] * fa + under[..., :3] * (1 - fa)
    out[..., 3] = np.maximum(rgba[..., 3], under[..., 3])
    return out


def save(arr, name, size=None, square=False):
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    if square:
        s = max(im.size)
        canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        canvas.alpha_composite(im, ((s - im.size[0]) // 2, (s - im.size[1]) // 2))
        im = canvas
    if size:
        im.thumbnail((size, size), Image.LANCZOS)
    im.save(os.path.join(OUT, name), optimize=True)
    print(name, im.size)
    return im


def items_on_white(a, min_frac=0.003):
    """Отдельные предметы на белом листе, слева направо."""
    m = a.min(axis=2) < 225
    m = ndi.binary_opening(m, iterations=2)
    lab, n = ndi.label(ndi.binary_dilation(m, iterations=12))
    H, W = m.shape
    boxes = []
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        if (lab[sl] == i).sum() < min_frac * H * W:
            continue
        sub = m[sl] & (lab[sl] == i)
        ys, xs = np.where(sub)
        y0, x0 = sl[0].start, sl[1].start
        boxes.append((y0 + ys.min(), y0 + ys.max() + 1, x0 + xs.min(), x0 + xs.max() + 1))
    return sorted(boxes, key=lambda b: b[2])


# --- Шапка: внутренняя часть чёрной рамки ---
hdr = Image.open(os.path.join(SRC, "header.jpg")).convert("RGB")
ha = np.asarray(hdr).astype(int)
dark = ha.max(axis=2) < 40
H, W = dark.shape
rows = [y for y in range(H) if dark[y, int(W * 0.2):int(W * 0.8)].mean() > 0.9]
cols = [x for x in range(int(W * 0.1)) if dark[int(H * 0.2):int(H * 0.8), x].mean() > 0.9]
cols_r = [x for x in range(int(W * 0.9), W) if dark[int(H * 0.2):int(H * 0.8), x].mean() > 0.9]
top = max(y for y in rows if y < H / 2) + 4
bottom = min(y for y in rows if y > H / 2) - 4
left = max(x for x in cols if x < cols[0] + 12) + 4
right = min(cols_r) - 4
hdr.crop((left, top, right, bottom)).save(os.path.join(OUT, "sheet-header.webp"), quality=84, method=6)
print("sheet-header.webp", (right - left, bottom - top))

# --- Рамка характеристики (одиночная, крупная) ---
ab = soft_alpha(rgb("ability.jpg"))
y0, y1, x0, x1 = bbox(ab[..., 3] > 20)
ab = ab[y0:y1, x0:x1]
save(ab, "ability-frame.png", 512, square=True)            # рамка с прозрачной серединой
ab_fill = fill_hole(ab)
abi = save(ab_fill, "ability.png", 256, square=True)        # значок характеристики
save(ab_fill, "score.png", 96, square=True)                 # маленький значок значения
save(ab_fill, "init.png", 192, square=True)                 # значок инициативы

# Владение спасброском: красный камень на нижнем шипе рамки
gem = Image.open(GEM).convert("RGBA")
prof = abi.copy()
gs = int(prof.size[0] * 0.2)
g = gem.resize((gs, gs), Image.LANCZOS)
prof.alpha_composite(g, ((prof.size[0] - gs) // 2, prof.size[1] - gs - int(prof.size[1] * 0.035)))
prof.save(os.path.join(OUT, "ability-prof.png"), optimize=True)
print("ability-prof.png", prof.size)
sp = prof.copy()
sp.thumbnail((96, 96), Image.LANCZOS)
sp.save(os.path.join(OUT, "score-prof.png"), optimize=True)
print("score-prof.png", sp.size)

# --- Лист 7: рамка уровня (средний предмет) ---
s7 = rgb("sheet7.jpg")
boxes = items_on_white(s7)
print("sheet7 items", boxes)
y0, y1, x0, x1 = boxes[1]
lv = soft_alpha(s7[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6])
save(fill_hole(lv), "level.png", 256, square=True)

# --- Разделитель (одиночный) ---
dv = soft_alpha(rgb("divider.jpg"))
y0, y1, x0, x1 = bbox(dv[..., 3] > 20)
save(dv[y0:y1, x0:x1], "section-divider.png", 640)

# --- Лист 8: монеты и звезда (иконки с тёмным фоном, белые промежутки) ---
s8 = rgb("sheet8.jpg")
m = s8.min(axis=2) < 200
lab, n = ndi.label(ndi.binary_opening(m, iterations=3))
icons = []
for i, sl in enumerate(ndi.find_objects(lab), 1):
    h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
    if h > s8.shape[0] * 0.2 and w > s8.shape[1] * 0.15:
        icons.append((sl[0].start, sl[0].stop, sl[1].start, sl[1].stop))
icons.sort(key=lambda b: (round(b[0] / 200), b[2]))
names = ["coin-pp", "coin-gp", "coin-ep", "coin-sp", "coin-cp", "icon-inspiration"]
print("sheet8 icons", len(icons))
for (y0, y1, x0, x1), name in zip(icons, names):
    # иконки на листе чуть шире, чем выше: режем квадрат по центру
    side = min(y1 - y0, x1 - x0)
    cy, cx = (y0 + y1) // 2, (x0 + x1) // 2
    y0, y1, x0, x1 = cy - side // 2, cy + side // 2, cx - side // 2, cx + side // 2
    im = Image.fromarray(s8[y0:y1, x0:x1].astype(np.uint8)).convert("RGBA")
    im.thumbnail((128, 128), Image.LANCZOS)
    im.save(os.path.join(OUT, name + ".png"), optimize=True)
    print(name, im.size)

# Звезда без квадрата: прозрачность по яркости над тёмным фоном иконки
y0, y1, x0, x1 = icons[5]
st = s8[y0:y1, x0:x1]
inset = int((y1 - y0) * 0.09)
st = st[inset:-inset, inset:-inset]
lum = st.max(axis=2)
alpha = np.clip((lum - 45) / 120.0, 0, 1)
rgba = np.zeros(st.shape[:2] + (4,), np.float32)
rgba[..., :3] = np.clip(st * 1.05, 0, 255)
rgba[..., 3] = alpha * 255
save(rgba, "inspiration.png", 180, square=True)
