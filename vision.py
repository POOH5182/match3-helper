"""화면 이미지 → 판(칸 배열) 읽기"""
import json, os
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {'R': '빨강', 'N': '남색', 'L': '하늘', 'W': '흰색', 'O': '주황'}


def split_cells(img, n=7):
    """판 영역 이미지(PIL) → n x n 칸 이미지(32x32)"""
    W, H = img.size; cw = W / n; ch = H / n
    return [[img.crop((int(c*cw), int(r*ch), int((c+1)*cw), int((r+1)*ch))).resize((32, 32))
             for c in range(n)] for r in range(n)]


def feature(cell):
    a = np.asarray(cell.convert('RGB')).astype(float) / 255
    ctr = a[8:24, 8:24].reshape(-1, 3)
    mid = a[4:28, 4:28].reshape(-1, 3)
    f = list(ctr.mean(0)) + list(mid.mean(0)) + list(ctr.std(0))
    lum = mid.mean(1)
    f += [(lum > 0.8).mean(), (lum < 0.3).mean()]
    th = np.asarray(cell.convert('RGB').resize((6, 6))).astype(float).ravel() / 255
    return np.concatenate([np.array(f) * 3, th * 0.6])


def arrow_kind(cell):
    """초록 화살표: '-' 가로 / '|' 세로 / None"""
    a = np.asarray(cell.convert('RGB')).astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    m = (g > r + 40) & (g > b + 20)
    if m.mean() < 0.05:
        return None
    ys, xs = np.nonzero(m)
    return '-' if xs.std() > ys.std() else '|'


def is_bomb(cell):
    a = np.asarray(cell.convert('RGB')).astype(int)
    ctr = a[12:26, 6:22]
    dark_blue = ctr.mean() / 255 < 0.40 and (ctr[..., 2] - ctr[..., 0]).mean() > 5
    tr = a[0:12, 18:32]; r, g, b = tr[..., 0], tr[..., 1], tr[..., 2]
    red = ((r > 170) & (g < 110) & (b < 110)).mean()
    return dark_blue and red > 0.10


class Reader:
    def __init__(self, path=os.path.join(HERE, 'samples.json')):
        d = json.load(open(path, encoding='utf-8'))
        self.X = np.array(d['X']); self.Y = np.array(d['Y'])
        self.mu = self.X.mean(0); self.sd = self.X.std(0) + 1e-6
        self.Xn = (self.X - self.mu) / self.sd
        # 같은 그림끼리의 보통 거리 → 이보다 많이 멀면 '모름'
        self.limit = float(d.get('limit', 1e9))
        self.templates = np.array(d['templates'], dtype=np.float32) if 'templates' in d else None

    def classify(self, cell):
        k = arrow_kind(cell)
        if k:
            return (None, k)
        if is_bomb(cell):
            return (None, '*')
        x = (feature(cell) - self.mu) / self.sd
        d = ((self.Xn - x) ** 2).sum(1)
        idx = np.argsort(d)[:5]
        if d[idx[0]] > self.limit:
            return ('?', None)          # 모르는 칸 (매치 계산에서 빠짐)
        vals, cnt = np.unique(self.Y[idx], return_counts=True)
        return (str(vals[cnt.argmax()]), None)

    def read(self, img, n=7):
        cells = split_cells(img, n)
        board = [[self.classify(c) for c in row] for row in cells]
        return board, is_fever(cells)


def is_fever(cells):
    """피버 때는 칸 테두리 배경이 주황빛으로 밝아짐"""
    v = []
    for row in cells:
        for cell in row:
            if cell is None:        # 테두리가 그려진 칸은 건너뜀
                continue
            a = np.asarray(cell.convert('RGB')).astype(float)
            for ys, xs in ((slice(1, 4), slice(1, 4)), (slice(1, 4), slice(28, 31)),
                           (slice(28, 31), slice(1, 4)), (slice(28, 31), slice(28, 31))):
                v.append(a[ys, xs].reshape(-1, 3))
    m = np.median(np.concatenate(v), 0)
    return (m[0] - m[2]) >= FEVER_THRESHOLD, float(m[0] - m[2])


FEVER_THRESHOLD = 95


def board_text(board):
    out = []
    for row in board:
        out.append(' '.join((a or '') + (s or '') or '?' for a, s in row))
    return '\n'.join(out)


GAUGE_MAX = 50


def read_gauge(img):
    """피버 게이지 막대 영역 이미지 → 0~50 (못 읽으면 None)
    채워진 부분: 금색/주황, 빈 부분: 어두운 색"""
    a = np.asarray(img.convert('RGB')).astype(int)
    H = a.shape[0]
    band = a[int(H * 0.3):max(int(H * 0.3) + 1, int(H * 0.7))]
    r, g, b = band[..., 0], band[..., 1], band[..., 2]
    gold = ((r > 140) & (g > 70) & (b < 110) & (r - b > 90)).mean(0) > 0.5
    dark = ((r + g + b) / 3 < 90).mean(0) > 0.5
    bar = np.nonzero(gold | dark)[0]
    filled = np.nonzero(gold)[0]
    if len(bar) < 20:
        return None
    if len(filled) == 0:
        return 0
    start, end = bar[0], bar[-1]
    frac = (filled[-1] - start + 1) / (end - start + 1)
    return int(round(min(1.0, frac) * GAUGE_MAX))


# ---------------- 판 위치 자동 찾기 (게임 창 전체에서) ----------------
def small_templates(T32, s=16):
    return np.array([np.asarray(Image.fromarray((t * 255).astype(np.uint8)).resize((s, s), Image.BILINEAR)).astype(np.float32) / 255 for t in T32])

def coarse(img, T16, cmin, cmax, n=7, s=16, cap=0.06, step=2):
    W, H = img.size; best = (1e9, None)
    Ti = T16[:, 2:-2, 2:-2].reshape(len(T16), -1)
    cell = cmin
    while cell <= cmax:
        f = s / cell; sw, sh = int(round(W * f)), int(round(H * f))
        if sw >= n * s and sh >= n * s:
            a = np.asarray(img.resize((sw, sh), Image.BILINEAR)).astype(np.float32) / 255
            for oy in range(0, sh - n * s + 1, step):
                for ox in range(0, sw - n * s + 1, step):
                    b = a[oy:oy + n * s, ox:ox + n * s].reshape(n, s, n, s, 3).transpose(0, 2, 1, 3, 4)
                    X = b[:, :, 2:-2, 2:-2].reshape(n * n, -1)
                    d = ((X[:, None, :] - Ti[None]) ** 2).mean(2).min(1)
                    sc = np.minimum(d, cap).sum()
                    if sc < best[0]:
                        best = (sc, (ox / f, oy / f, n * s / f, n * s / f))
        cell *= 1.03
    return best

def cells_full(img, box, n=7, S=32):
    x, y, w, h = box; cw, ch = w / n, h / n
    return np.array([np.asarray(img.resize((S, S), Image.BILINEAR,
            box=(x + c*cw, y + r*ch, x + (c+1)*cw, y + (r+1)*ch))).astype(np.float32) / 255
            for r in range(n) for c in range(n)])

def fscore(img, box, T, n=7, cap=0.06):
    A = cells_full(img, box, n)[:, 2:-2, 2:-2]
    d = ((A[:, None] - T[None, :, 2:-2, 2:-2]) ** 2).mean((2, 3, 4))
    return np.minimum(d.min(1), cap).sum()

def fine(img, box, T, n=7):
    W, H = img.size
    ok = lambda c: c[0] >= 0 and c[1] >= 0 and c[0] + c[2] <= W and c[1] + c[3] <= H and c[2] > 30 and c[3] > 30
    best = list(box); cur = fscore(img, best, T, n) if ok(best) else 1e9; cell = box[2] / n
    for st in (cell * 0.08, cell * 0.04, cell * 0.02, 0.5):
        imp = True
        while imp:
            imp = False
            for i in range(4):
                for d in (-st, st):
                    c = best[:]; c[i] += d
                    if not ok(c): continue
                    s = fscore(img, c, T, n)
                    if s < cur - 1e-9: cur, best, imp = s, c, True
    return best, cur

def locate(img, T32, n=7):
    W, H = img.size
    T16 = small_templates(T32)
    cmin = min(W, H) * 0.45 / n; cmax = min(W, H) * 1.0 / n
    sc, box = coarse(img, T16, cmin, cmax, n)
    if box is None:
        return None, None
    return fine(img, list(box), T32, n)

def find_gauge(img, board):
    """판 위쪽에서 긴 가로 막대(금색=찬 부분, 어두운색=빈 부분)를 찾기"""
    bx, by, bw, bh = board
    top = 0; bottom = int(by)
    if bottom < 10:
        return None
    a = np.asarray(img.crop((0, top, img.width, bottom))).astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    gold = (r > 140) & (g > 70) & (b < 110) & (r - b > 90)
    dark = (r + g + b) / 3 < 75
    m = gold | dark
    best = None
    for y in range(a.shape[0]):
        row = m[y]
        # 가장 긴 연속 구간
        run = 0; mx = 0; end = 0
        for x, v in enumerate(row):
            run = run + 1 if v else 0
            if run > mx: mx, end = run, x
        if mx >= bw * 0.7 and gold[y].sum() > 0:
            best = (best or []) + [(y, end - mx + 1, end)]
    if not best:
        return None
    # 가장 아래쪽(판에 가까운) 막대 덩어리
    ys = [t[0] for t in best]
    groups = []; cur = [best[0]]
    for t in best[1:]:
        if t[0] == cur[-1][0] + 1: cur.append(t)
        else: groups.append(cur); cur = [t]
    groups.append(cur)
    grp = max(groups, key=lambda gr: (len(gr) >= 4, gr[-1][0]))
    if len(grp) < 4:
        return None
    y0, y1 = grp[0][0], grp[-1][0]
    x0 = int(np.median([t[1] for t in grp])); x1 = int(np.median([t[2] for t in grp]))
    return (x0, top + y0, x1 - x0 + 1, y1 - y0 + 1)
