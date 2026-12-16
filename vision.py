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


def _fit_score(reader, img, box, n):
    """이 위치로 칸을 나눴을 때 각 칸이 학습한 그림과 얼마나 닮았는지 (작을수록 좋음)"""
    x0, y0, w, h = box
    cw, ch = w / n, h / n
    tot = 0.0
    for r in range(n):
        for c in range(n):
            cell = img.crop((int(x0 + c*cw), int(y0 + r*ch), int(x0 + (c+1)*cw), int(y0 + (r+1)*ch))).resize((32, 32))
            if arrow_kind(cell) or is_bomb(cell):
                continue
            x = (feature(cell) - reader.mu) / reader.sd
            tot += min(float(((reader.Xn - x) ** 2).sum(1).min()), 400.0)
    return tot


def refine(reader, img, box, n=7):
    """대충 잡은 영역(box: img 안 좌표 x,y,w,h)을 칸에 딱 맞게 자동 보정"""
    best = list(map(float, box))
    cur = _fit_score(reader, img, best, n)
    cell = min(box[2], box[3]) / n
    # 먼저 넓게: 위치·크기를 여러 조합으로 대충 훑기
    base = best[:]
    for ds in (-0.2, 0.0, 0.2):
        for dx in (-0.3, -0.15, 0.0, 0.15, 0.3):
            for dy in (-0.3, -0.15, 0.0, 0.15, 0.3):
                cand = [base[0] + dx * cell, base[1] + dy * cell,
                        base[2] + ds * cell, base[3] + ds * cell]
                if cand[0] < 0 or cand[1] < 0 or cand[0] + cand[2] > img.width or cand[1] + cand[3] > img.height:
                    continue
                sc = _fit_score(reader, img, cand, n)
                if sc < cur:
                    cur, best = sc, cand
    for step in (cell * 0.12, cell * 0.06, cell * 0.03, max(1.0, cell * 0.015)):
        improved = True
        while improved:
            improved = False
            for i in range(4):
                for d in (-step, step):
                    cand = best[:]; cand[i] += d
                    if cand[2] < 50 or cand[3] < 50 or cand[0] < 0 or cand[1] < 0 \
                            or cand[0] + cand[2] > img.width or cand[1] + cand[3] > img.height:
                        continue
                    s = _fit_score(reader, img, cand, n)
                    if s < cur - 1e-6:
                        cur, best, improved = s, cand, True
    return tuple(int(round(v)) for v in best), cur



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
