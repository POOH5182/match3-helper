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
    """터지는 칸 모으기. 아이템 효과 규칙:
    - 3개 맞추기/누르기로 터진 아이템 → 효과 나감
    - 폭탄 범위(3x3) 안의 아이템 → 효과 나감 (폭탄은 또 터지고, 화살표도 줄을 지움)
    - 화살표 줄 안의 화살표 → 효과 나감 (그 줄도 지움)
    - 화살표 줄 안의 폭탄·빛나는 동물 → 효과 없이 그냥 사라짐"""
    R, C = len(g), len(g[0])
    gone = set()          # 사라지는 칸
    fired = set()         # 효과가 나간 아이템
    todo = [(p, True) for p in cells]
    while todo:
        p, active = todo.pop()
        gone.add(p)
        if not active or p in fired:
            continue
        r, c = p; s = g[r][c][1]
        if not s:
            continue
        fired.add(p)
        if s == '*':
            area = [(r+i, c+j) for i in (-1, 0, 1) for j in (-1, 0, 1)]; act = True
        elif s == '-':
            area = [(r, j) for j in range(C)]; act = False
        elif s == '|':
            area = [(i, c) for i in range(R)]; act = False
        elif s == '!':
            a = g[r][c][0]
            area = [(i, j) for i in range(R) for j in range(C) if a and g[i][j][0] == a]; act = True
        else:
            area = []; act = False
        for q in area:
            if 0 <= q[0] < R and 0 <= q[1] < C and q != p:
                if s in '-|' and g[q[0]][q[1]][1] in ('-', '|') and q not in fired:
                    todo.append((q, True))      # 화살표가 지나간 자리의 화살표는 효과 나감
                elif act and q not in fired:
                    todo.append((q, True))
                elif q not in gone:
                    todo.append((q, False))
    return gone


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


# ---------------- 피버 게이지 + 남은 이동 횟수까지 생각하는 계산 ----------------
import math

GAUGE_MAX = 50      # 블록 1개 = 게이지 1칸
FEVER_MOVES = 5     # 피버는 5회
FEVER_MULT = 5      # 피버 때 점수 5배
TOTAL_MOVES = 50    # 한 판에 이동 50번
AVG_CLEAR = 4.5     # 평소 한 수에 평균 터지는 블록 (게이지가 언제 찰지 어림)
SAVE_PENALTY = 100  # 피버 때 쓸 수 있는 아이템을 평소에 쓰면 크게 깎음
EXCESS_PENALTY = 3  # 아이템이 남아돌 때: 일반 수보다 3개 넘게 더 터질 때만 사용


def _step(n, u, gauge, fever_left, penalty):
    """한 수의 점수와, 그 뒤 게이지/피버 남은 횟수"""
    if fever_left > 0:
        return n * FEVER_MULT, gauge, fever_left - 1
    v = n - penalty * u
    gauge += n
    if gauge >= GAUGE_MAX:
        return v, 0, FEVER_MOVES      # 이번 수로 게이지가 차면 다음 수부터 피버
    return v, gauge, 0


def _plan(g, gauge, fever_left, depth, penalty, width=6):
    if depth == 0:
        return 0
    cand = moves(g)
    if not cand:
        return 0
    cand.sort(key=lambda x: x[2], reverse=True)
    return max(v + _plan(h, ng, nf, depth - 1, penalty, width)
               for v, h, ng, nf in ((*_step(n, u, gauge, fever_left, penalty)[:1], h,
                                     *_step(n, u, gauge, fever_left, penalty)[1:])
                                    for _, h, n, u in cand[:width]))


def count_specials(g):
    return sum(1 for row in g for a, s in row if s)


def decide(g, gauge=None, fever=False, fever_left=0, moves_left=None):
    """최선의 수 + 이유
    gauge: 0~50 (모르면 None), fever: 지금 피버인지, fever_left: 피버 남은 횟수,
    moves_left: 이 판에 남은 이동 횟수 (모르면 None)
    돌려주는 값: (행동, 터지는 수, 쓴 아이템 수, 이유) 또는 None"""
    cand = moves(g)
    if not cand:
        return None
    M = moves_left if moves_left is not None else 99
    if fever and fever_left <= 0:
        fever_left = FEVER_MOVES
    if not fever:
        fever_left = 0
    S = count_specials(g)

    # 1) 아이템을 얼마나 아낄지
    if fever_left > 0:
        penalty, why = 0, '피버(5배): 아이템 사용'
    else:
        if gauge is None:
            need = None
            reachable = M > 3
            ahead = FEVER_MOVES if reachable else 0
        else:
            need = max(1, math.ceil((GAUGE_MAX - gauge) / AVG_CLEAR))
            reachable = need < M
            ahead = min(FEVER_MOVES, M - need) if reachable else 0
        if not reachable:
            penalty, why = 0, '남은 횟수 안에 피버가 안 와요: 아이템 사용'
        elif S > ahead:
            penalty, why = EXCESS_PENALTY, f'아이템 {S}개 > 피버 때 쓸 수 있는 {ahead}번: 남는 아이템은 사용'
        else:
            penalty, why = SAVE_PENALTY, '아이템은 피버 때까지 아낌'

    # 2) 어떤 수가 좋은지
    depth = max(1, min(3, M))
    near_fever = fever_left > 0 or (gauge is not None and
                                    gauge + depth * max(n for _, _, n, _ in cand) >= GAUGE_MAX)
    if near_fever and gauge is not None:
        res = []
        for act, h, n, u in cand:
            v, ng, nf = _step(n, u, gauge, fever_left, penalty)
            res.append((v + _plan(h, ng, nf, depth - 1, penalty), v, act, n, u))
        res.sort(key=lambda x: (x[0], x[1]), reverse=True)
        _, _, act, n, u = res[0]
    else:
        mult = FEVER_MULT if fever_left > 0 else 1
        top = max(n * mult - penalty * u for _, _, n, u in cand)
        tied = [x for x in cand if x[2] * mult - penalty * x[3] == top]
        if len(tied) > 1 and depth > 1:
            tied.sort(key=lambda x: look(x[1], depth - 1, penalty), reverse=True)
        act, _, n, u = tied[0]
    return act, n, u, why
