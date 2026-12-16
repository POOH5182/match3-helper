"""최선의 수 계산 (보이는 블록만 계산, 위에서 새로 떨어지는 블록은 '모름'으로 처리)

칸 표현: (동물, 특수) 튜플
  동물: 'R','N','L','W','O' 같은 글자 또는 None
  특수: None, '*'(폭탄 3x3), '-'(가로줄), '|'(세로줄), '!'(같은 동물 전부)
"""

def find_matches(g):
    R, C = len(g), len(g[0]); hit = set()
    for r in range(R):
        for c in range(C):
            a = g[r][c][0]
            if not a:
                continue
            if c + 2 < C and g[r][c+1][0] == a and g[r][c+2][0] == a:
                k = c
                while k < C and g[r][k][0] == a:
                    hit.add((r, k)); k += 1
            if r + 2 < R and g[r+1][c][0] == a and g[r+2][c][0] == a:
                k = r
                while k < R and g[k][c][0] == a:
                    hit.add((k, c)); k += 1
    return hit


def expand(g, cells):
    R, C = len(g), len(g[0]); done = set(); todo = list(cells)
    while todo:
        p = todo.pop()
        if p in done:
            continue
        done.add(p); r, c = p; s = g[r][c][1]
        if s == '*':
            area = [(r+i, c+j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
        elif s == '-':
            area = [(r, j) for j in range(C)]
        elif s == '|':
            area = [(i, c) for i in range(R)]
        elif s == '!':
            a = g[r][c][0]
            area = [(i, j) for i in range(R) for j in range(C) if a and g[i][j][0] == a]
        else:
            area = []
        todo += [q for q in area if 0 <= q[0] < R and 0 <= q[1] < C]
    return done


EMPTY = (None, None)


def resolve(g, first):
    """터뜨리기 + 떨어지기 + 연쇄. g를 직접 바꿈. (터진 수, 쓴 특수 블록 수)"""
    R, C = len(g), len(g[0]); total = used = 0; cells = first
    while cells:
        boom = expand(g, cells)
        total += len(boom)
        used += sum(1 for r, c in boom if g[r][c][1])
        for r, c in boom:
            g[r][c] = None
        for c in range(C):
            col = [g[r][c] for r in range(R) if g[r][c] is not None]
            col = [EMPTY] * (R - len(col)) + col
            for r in range(R):
                g[r][c] = col[r]
        cells = find_matches(g)
    return total, used


def moves(g):
    """가능한 행동 전부: (행동, 결과판, 터진 수, 쓴 특수 수)
    행동 = ('tap', (r,c)) 또는 ('swap', (r,c), (r2,c2))"""
    R, C = len(g), len(g[0]); out = []
    for r in range(R):
        for c in range(C):
            if g[r][c][1]:
                h = [row[:] for row in g]
                n, u = resolve(h, {(r, c)})
                out.append((('tap', (r, c)), h, n, u))
            for r2, c2 in ((r, c+1), (r+1, c)):
                if r2 >= R or c2 >= C:
                    continue
                if g[r][c] == EMPTY or g[r2][c2] == EMPTY:
                    continue
                h = [row[:] for row in g]
                h[r][c], h[r2][c2] = h[r2][c2], h[r][c]
                m = find_matches(h)
                if m:
                    n, u = resolve(h, m)
                    out.append((('swap', (r, c), (r2, c2)), h, n, u))
    return out


def score(n, u, penalty):
    return n - penalty * u


def look(g, depth, penalty):
    if depth == 0:
        return 0
    return max((score(n, u, penalty) + look(h, depth - 1, penalty)
                for _, h, n, u in moves(g)), default=0)


def best_move(g, mode="normal"):
    """mode: normal(평소: 특수 블록은 피버까지 아낌) / fever / last
    1순위: 이번 수 점수, 같으면 다음 2수까지 계산해서 더 좋은 수"""
    penalty = 100 if mode == "normal" else 0
    cand = moves(g)
    if not cand:
        return None
    top = max(score(n, u, penalty) for _, _, n, u in cand)
    tied = [x for x in cand if score(x[2], x[3], penalty) == top]
    if len(tied) > 1:
        tied.sort(key=lambda x: look(x[1], 2, penalty), reverse=True)
    act, _, n, u = tied[0]
    return act, n, u


def parse(text):
    """'R N L-  *' 같은 글자 판 → 칸 배열 (시험용)"""
    S = set("*-|!")
    return [[(t[0] if t[0] not in S else None, t[-1] if t[-1] in S else None)
             for t in line.split()] for line in text.strip().splitlines()]


# ---------------- 피버 게이지까지 생각하는 계산 ----------------
GAUGE_MAX = 50      # 블록 1개 = 게이지 1칸
FEVER_MOVES = 5     # 피버는 5회
FEVER_MULT = 5      # 피버 때 점수 5배
SAVE_PENALTY = 100  # 피버가 아닐 때 특수 블록을 쓰면 크게 깎음 (피버까지 아끼기)


def _plan(g, gauge, fever_left, depth, last, width=6):
    """앞으로 depth수 동안 얻을 수 있는 최고 점수(배수 포함)"""
    if depth == 0:
        return 0
    cand = moves(g)
    if not cand:
        return 0
    cand.sort(key=lambda x: x[2], reverse=True)
    best = -1e9
    for _, h, n, u in cand[:width]:
        v, ng, nf = _step(n, u, gauge, fever_left, last)
        best = max(best, v + _plan(h, ng, nf, depth - 1, last, width))
    return best


def _step(n, u, gauge, fever_left, last):
    """한 수의 점수와, 그 뒤 게이지/피버 남은 횟수"""
    if fever_left > 0:
        return n * FEVER_MULT, gauge, fever_left - 1
    v = n - (0 if last else SAVE_PENALTY * u)
    gauge += n
    if gauge >= GAUGE_MAX:
        return v, 0, FEVER_MOVES      # 이번 수로 게이지가 차면 다음 수부터 피버
    return v, gauge, 0


def best_move_fever(g, gauge, fever_left, last=False, depth=3):
    """게이지(0~50)와 피버 남은 횟수를 알 때: 이번 수 포함 3수 합계가 가장 큰 수
    합계가 같으면 이번 수 점수가 큰 쪽"""
    cand = moves(g)
    if not cand:
        return None
    if fever_left == 0 and not last:
        reach = gauge + depth * max(n for _, _, n, _ in cand)
        if reach < GAUGE_MAX:
            return best_move(g, 'normal')    # 피버가 멀면: 이번 수 우선, 같으면 다음 2수
    res = []
    for act, h, n, u in cand:
        v, ng, nf = _step(n, u, gauge, fever_left, last)
        total = v + _plan(h, ng, nf, depth - 1, last)
        res.append((total, v, act, n, u))
    res.sort(key=lambda x: (x[0], x[1]), reverse=True)
    total, v, act, n, u = res[0]
    return act, n, u
