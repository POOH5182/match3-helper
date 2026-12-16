"""3매치 퍼즐 도우미
- 화면의 판 영역을 지정하면 실시간으로 읽어서
- 최선의 수를 화면 위에 테두리로 표시해 줌
  (초록 테두리 2개 = 두 칸 바꾸기, 노란 테두리 1개 = 특수 블록 누르기)
"""
import ctypes, json, os, sys, threading, traceback
import tkinter as tk
from tkinter import messagebox

import mss
from PIL import Image

import solver, vision, updater

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, 'config.json')
WIN = sys.platform.startswith('win')

if WIN:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # 화면 배율(125% 등)과 좌표 맞추기
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

TRANSPARENT = '#ff00fe'
INTERVAL_MS = 150
# 공개 저장소에 올리면 자동으로 이 주소에서 새 버전을 확인함
DEFAULT_UPDATE_URL = 'https://raw.githubusercontent.com/pooh5182/match3-helper/main/'
MSS = getattr(mss, 'MSS', None) or mss.mss


def load_config():
    try:
        return json.load(open(CONFIG, encoding='utf-8'))
    except Exception:
        return {}


def save_config(cfg):
    json.dump(cfg, open(CONFIG, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


class Overlay:
    """판 위에 겹쳐 뜨는 투명 창 (마우스 클릭은 아래 게임으로 통과)"""

    def __init__(self, root):
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes('-topmost', True)
        self.win.configure(bg=TRANSPARENT)
        if WIN:
            self.win.attributes('-transparentcolor', TRANSPARENT)
        self.canvas = tk.Canvas(self.win, bg=TRANSPARENT, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.win.withdraw()
        self.region = None
        self.ready = False

    def _setup_win32(self):
        if not WIN or self.ready:
            return
        self.ready = True
        try:
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.win.winfo_id())
            GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = -20, 0x80000, 0x20, 0x80
            style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW)
            # 화면 캡처에 이 창이 찍히지 않게 (윈도우10 2004 이상)
            u.SetWindowDisplayAffinity(hwnd, 0x11)
        except Exception:
            pass

    def place(self, region):
        self.region = region
        x, y, w, h = region
        self.win.geometry(f'{w}x{h}+{x}+{y}')

    def show(self, cells, n, color, grid=False):
        self.canvas.delete('all')
        if (not cells and not grid) or not self.region:
            self.win.withdraw()
            return
        x, y, w, h = self.region
        cw, ch = w / n, h / n
        if grid:
            for i in range(n + 1):
                self.canvas.create_line(i * cw, 0, i * cw, h, fill='#ff2bd6', width=1)
                self.canvas.create_line(0, i * ch, w, i * ch, fill='#ff2bd6', width=1)
        for r, c in cells or []:
            x0, y0 = c * cw + 2, r * ch + 2
            self.canvas.create_rectangle(x0, y0, x0 + cw - 4, y0 + ch - 4, outline=color, width=6)
        if self.win.state() != 'normal':
            self.win.deiconify()
            self.win.lift()
        self.win.update_idletasks()
        self._setup_win32()

    def clear(self):
        self.canvas.delete('all')
        self.win.withdraw()

    def visible(self):
        return self.win.state() == 'normal'


class RegionPicker:
    """화면 전체를 어둡게 덮고, 마우스로 판 영역을 드래그해서 지정"""

    def __init__(self, root, on_done, text='판 전체를 대충 드래그하세요. 칸에 맞추는 건 자동으로 해요  (취소: Esc)'):
        self.on_done = on_done
        with MSS() as s:
            mon = s.monitors[0]   # 모니터 전체(여러 대 포함)
        self.ox, self.oy = mon['left'], mon['top']
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes('-topmost', True)
        self.top.attributes('-alpha', 0.35)
        self.top.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        self.cv = tk.Canvas(self.top, bg='black', highlightthickness=0, cursor='cross')
        self.cv.pack(fill='both', expand=True)
        self.cv.create_text(mon['width'] // 2, 60, fill='white', font=('맑은 고딕', 20, 'bold'),
                            text=text)
        self.start = None; self.rect = None
        self.cv.bind('<ButtonPress-1>', self.press)
        self.cv.bind('<B1-Motion>', self.drag)
        self.cv.bind('<ButtonRelease-1>', self.release)
        self.top.bind('<Escape>', lambda e: self.top.destroy())
        self.top.focus_force()

    def press(self, e):
        self.start = (e.x, e.y)
        self.start_root = (e.x_root, e.y_root)
        self.rect = self.cv.create_rectangle(e.x, e.y, e.x, e.y, outline='#00ff66', width=3)

    def drag(self, e):
        if self.start:
            self.cv.coords(self.rect, self.start[0], self.start[1], e.x, e.y)

    def release(self, e):
        if not self.start:
            return
        x0, y0 = self.start_root
        x, y = min(x0, e.x_root), min(y0, e.y_root)
        w, h = abs(e.x_root - x0), abs(e.y_root - y0)
        self.top.destroy()
        if w > 30 and h > 8:
            self.on_done((x, y, w, h))


class App:
    def __init__(self):
        self.cfg = load_config()
        self.root = tk.Tk()
        self.root.title('3매치 퍼즐 도우미 v' + updater.local_version())
        self.root.attributes('-topmost', True)
        self.root.resizable(False, False)
        self.reader = vision.Reader()
        self.overlay = Overlay(self.root)
        self.sct = MSS()
        self.running = False
        self.history = []          # 최근 읽은 판들 (깜빡임 걸러내기)
        self.solved = None         # 마지막으로 계산한 판
        self.highlight = []        # 지금 테두리를 그린 칸
        self.solving = False
        self.fever_left = 0
        self.prev_fever = False
        self.last_counted = None   # 마지막으로 '수를 뒀다'고 센 판
        self.gauge = None
        self.gauge_region = tuple(self.cfg['gauge_region']) if self.cfg.get('gauge_region') else None
        self.region = tuple(self.cfg['region']) if self.cfg.get('region') else None
        self.n = tk.IntVar(value=self.cfg.get('grid', 7))
        self.mode = tk.StringVar(value='auto')
        self.show_grid = tk.BooleanVar(value=False)
        self.moves_left = tk.IntVar(value=solver.TOTAL_MOVES)
        self.build_ui()
        if self.region:
            self.overlay.place(self.region)
        self.root.bind('<Key>', self.on_key)
        self.root.after(1500, lambda: self.check_update(silent=True))

    # ---------- 화면 ----------
    def build_ui(self):
        f = tk.Frame(self.root, padx=10, pady=8); f.pack()
        row = tk.Frame(f); row.pack(fill='x')
        tk.Button(row, text='① 판 영역 지정', command=self.pick, width=14).pack(side='left')
        self.btn = tk.Button(row, text='② 시작', command=self.toggle, width=10, bg='#d8f5d8')
        self.btn.pack(side='left', padx=6)
        tk.Label(row, text='칸 수').pack(side='left')
        tk.Spinbox(row, from_=5, to=10, width=3, textvariable=self.n, command=self.grid_changed).pack(side='left')

        row2 = tk.Frame(f); row2.pack(fill='x', pady=(6, 0))
        tk.Button(row2, text='칸 위치 자동 맞춤', command=self.auto_align).pack(side='left')
        tk.Checkbutton(row2, text='격자 보기', variable=self.show_grid, command=self.redraw).pack(side='left', padx=6)
        tk.Button(row2, text='피버 게이지 영역(선택)', command=self.pick_gauge).pack(side='left')

        tk.Label(f, text='방향키: 판 영역 이동 / Shift+방향키: 크기 조절', fg='#666', anchor='w').pack(fill='x')

        m = tk.LabelFrame(f, text='모드', padx=6, pady=2); m.pack(fill='x', pady=6)
        for val, txt in (('auto', '자동(피버 감지)'), ('normal', '평소'), ('fever', '피버'), ('last', '마지막 기회')):
            tk.Radiobutton(m, text=txt, value=val, variable=self.mode, command=self.force_resolve).pack(side='left')

        mv = tk.Frame(f, bd=1, relief='groove', padx=6, pady=4); mv.pack(fill='x', pady=(0, 6))
        tk.Label(mv, text='남은 이동', font=('맑은 고딕', 11)).pack(side='left')
        self.movelbl = tk.Label(mv, text='', font=('맑은 고딕', 20, 'bold'), fg='#d33', width=7)
        self.movelbl.pack(side='left')
        tk.Button(mv, text='－1', width=3, command=lambda: self.add_moves(-1)).pack(side='left')
        tk.Button(mv, text='＋1', width=3, command=lambda: self.add_moves(1)).pack(side='left', padx=(2, 8))
        tk.Button(mv, text='새 게임(50)', command=self.new_game).pack(side='left')
        self.feverlbl = tk.Label(mv, text='', font=('맑은 고딕', 10, 'bold'), fg='#e70')
        self.feverlbl.pack(side='right')
        self.update_moves()

        self.status = tk.Label(f, text='판 영역을 먼저 지정하세요.' if not self.region else '시작을 누르세요.',
                               font=('맑은 고딕', 11, 'bold'), fg='#1a5', anchor='w', justify='left', wraplength=400)
        self.status.pack(fill='x')
        self.boardlbl = tk.Label(f, text='', font=('Consolas', 11), justify='left', anchor='w')
        self.boardlbl.pack(fill='x', pady=4)

        bottom = tk.Frame(f); bottom.pack(fill='x')
        tk.Button(bottom, text='업데이트 확인', command=self.check_update).pack(side='left')
        tk.Button(bottom, text='업데이트 주소', command=self.set_update_url).pack(side='left', padx=6)
        tk.Label(bottom, text='초록 2칸=바꾸기  노랑 1칸=누르기', fg='#666').pack(side='right')

    def grid_changed(self):
        self.cfg['grid'] = self.n.get(); save_config(self.cfg); self.force_resolve(); self.redraw()

    def set_region(self, region, msg=None):
        self.region = tuple(int(v) for v in region)
        self.cfg['region'] = list(self.region); save_config(self.cfg)
        self.overlay.place(self.region)
        self.force_resolve()
        self.redraw()
        if msg:
            self.status.config(text=msg, fg='#1a5')

    def redraw(self):
        color = '#ffd400' if len(self.highlight) == 1 else '#00ff55'
        self.overlay.show(self.highlight, self.n.get(), color, grid=self.show_grid.get())

    def on_key(self, e):
        if not self.region or e.keysym not in ('Left', 'Right', 'Up', 'Down'):
            return
        x, y, w, h = self.region
        d = {'Left': (-1, 0), 'Right': (1, 0), 'Up': (0, -1), 'Down': (0, 1)}[e.keysym]
        if e.state & 0x1:      # Shift → 크기
            w += d[0]; h += d[1]
        else:
            x += d[0]; y += d[1]
        self.set_region((x, y, w, h), f'영역 {x},{y} 크기 {w}x{h}')

    def pick(self):
        was = self.running
        self.running = False
        self.highlight = []
        self.overlay.clear()

        def done(region):
            self.set_region(region)
            self.auto_align(then_start=was)
        self.root.after(100, lambda: RegionPicker(self.root, done))

    def auto_align(self, then_start=False):
        if not self.region:
            messagebox.showinfo('안내', '먼저 ① 판 영역 지정을 해주세요.')
            return
        x, y, w, h = self.region
        n = self.n.get()
        pad = int(max(w, h) / n * 0.6)
        mon = self.sct.monitors[0]
        gx, gy = max(mon['left'], x - pad), max(mon['top'], y - pad)
        gx2 = min(mon['left'] + mon['width'], x + w + pad)
        gy2 = min(mon['top'] + mon['height'], y + h + pad)
        self.highlight = []
        self.overlay.clear()
        self.root.update()
        shot = self.sct.grab({'left': gx, 'top': gy, 'width': gx2 - gx, 'height': gy2 - gy})
        img = Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')
        self.status.config(text='칸 위치를 맞추는 중... (몇 초 걸려요)', fg='#36c')

        def work():
            try:
                box, _ = vision.refine(self.reader, img, (x - gx, y - gy, w, h), n)
                res = (box[0] + gx, box[1] + gy, box[2], box[3])
            except Exception as e:
                res = e
            self.root.after(0, lambda: finish(res))

        def finish(res):
            if isinstance(res, Exception):
                self.status.config(text='자동 맞춤 실패: ' + str(res), fg='#c22')
            else:
                self.show_grid.set(True)
                self.set_region(res, '칸 위치를 맞췄어요. 분홍 격자가 칸과 맞는지 보고, 맞으면 격자 보기를 끄세요.')
            if then_start and not self.running:
                self.toggle()
        threading.Thread(target=work, daemon=True).start()

    def update_moves(self):
        self.movelbl.config(text=f'{self.moves_left.get()} / {solver.TOTAL_MOVES}')
        info = []
        if self.fever_left:
            info.append(f'피버 {self.fever_left}회 남음')
        if self.gauge is not None and not self.fever_left:
            info.append(f'게이지 {self.gauge}/{solver.GAUGE_MAX}')
        self.feverlbl.config(text='  '.join(info))

    def add_moves(self, d):
        self.moves_left.set(max(0, min(solver.TOTAL_MOVES, self.moves_left.get() + d)))
        self.update_moves(); self.force_resolve()

    def new_game(self):
        self.moves_left.set(solver.TOTAL_MOVES)
        self.fever_left = 0
        self.last_counted = None
        self.update_moves(); self.force_resolve()
        self.status.config(text='새 게임: 남은 이동 50번으로 맞췄어요.', fg='#1a5')

    def pick_gauge(self):
        def done(region):
            self.gauge_region = tuple(int(v) for v in region)
            self.cfg['gauge_region'] = list(self.gauge_region); save_config(self.cfg)
            self.force_resolve()
            self.status.config(text='피버 게이지 영역 저장됨. 이제 게이지까지 생각해서 계산해요.', fg='#1a5')
        self.root.after(100, lambda: RegionPicker(self.root, done,
                        '피버 게이지 막대(채워지는 노란 줄)만 드래그하세요. 글자는 빼고요  (취소: Esc)'))

    def toggle(self):
        if not self.region:
            messagebox.showinfo('안내', '먼저 ① 판 영역 지정을 해주세요.')
            return
        self.running = not self.running
        self.btn.config(text='정지' if self.running else '② 시작', bg='#f5d8d8' if self.running else '#d8f5d8')
        if self.running:
            self.force_resolve()
            self.tick()
        else:
            self.highlight = []
            self.redraw()
            self.status.config(text='정지됨')

    def force_resolve(self):
        self.solved = None
        self.history = []

    # ---------- 반복: 캡처 → 읽기 → 계산 ----------
    def grab(self):
        x, y, w, h = self.region
        shot = self.sct.grab({'left': x, 'top': y, 'width': w, 'height': h})
        return Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')

    def tick(self):
        if not self.running:
            return
        try:
            self.step()
        except Exception as e:
            self.status.config(text='오류: ' + str(e), fg='#c22')
            traceback.print_exc()
        self.root.after(INTERVAL_MS, self.tick)

    def step(self):
        n = self.n.get()
        cells = vision.split_cells(self.grab(), n)
        hl = set(self.highlight)
        board = []
        for r in range(n):
            row = []
            for c in range(n):
                if (r, c) in hl and self.solved:
                    row.append(self.solved[r][c])      # 테두리가 그려진 칸은 그리기 전 값 사용
                else:
                    row.append(self.reader.classify(cells[r][c]))
            board.append(row)
        clean = [[cells[r][c] for c in range(n)] for r in range(n)]
        for r, c in hl:
            if r < n and c < n:
                clean[r][c] = None
        fever, _ = vision.is_fever(clean)
        if self.gauge_region:
            gx, gy, gw, gh = self.gauge_region
            sh = self.sct.grab({'left': gx, 'top': gy, 'width': gw, 'height': gh})
            self.gauge = vision.read_gauge(Image.frombytes('RGB', sh.size, sh.bgra, 'raw', 'BGRX'))
        # 최근 5번 중 가장 많이 나온 값으로 (캐릭터 움직임 때문에 생기는 깜빡임 제거)
        self.history = (self.history + [board])[-5:]
        if len(self.history) < 3:
            return
        smooth = []
        for r in range(n):
            row = []
            for c in range(n):
                vals = [b[r][c] for b in self.history]
                row.append(max(set(vals), key=vals.count))
            smooth.append(row)
        def calm(k):
            return all(sum(b[r][c] != smooth[r][c] for r in range(n) for c in range(n)) <= 1
                       for b in self.history[-k:])
        settled = calm(3)

        # 수를 뒀는지 세기: 판이 0.7초 넘게 멈춘 상태에서, 지난번 센 판과 3칸 이상 다르면 1번
        if len(self.history) == 5 and calm(5):
            if self.last_counted is None:
                self.last_counted = smooth
            elif sum(smooth[r][c] != self.last_counted[r][c] for r in range(n) for c in range(n)) >= 3:
                self.last_counted = smooth
                self.moves_left.set(max(0, self.moves_left.get() - 1))
                if self.prev_fever and self.fever_left > 1:
                    self.fever_left -= 1          # 피버 중에 둔 수
        if fever and not self.prev_fever:
            self.fever_left = solver.FEVER_MOVES
        if not fever:
            self.fever_left = 0
        self.prev_fever = fever
        self.update_moves()

        if self.solved is not None:
            diff = sum(smooth[r][c] != self.solved[r][c] for r in range(n) for c in range(n))
            if diff >= 3 and self.highlight:
                # 블록이 크게 바뀜(수를 둠) → 테두리 지우고 멈출 때까지 기다림
                self.highlight = []
                self.redraw()
            if diff == 0:
                return
        if settled and not self.solving and smooth != self.solved:
            self.solving = True
            self.solved = smooth
            self.boardlbl.config(text=vision.board_text(smooth))
            mode = self.mode.get()
            if mode == 'normal':
                fever = False
            elif mode == 'fever':
                fever = True
            ml = 1 if mode == 'last' else self.moves_left.get()
            args = (smooth, n, self.gauge, fever, self.fever_left if fever else 0, ml)
            threading.Thread(target=self.solve, args=args, daemon=True).start()

    def solve(self, board, n, gauge, fever, fever_left, moves_left):
        unknown = sum(1 for row in board for a, s in row if a == '?')
        g = [[solver.EMPTY if a == '?' else (a, s) for a, s in row] for row in board]
        try:
            res = None if moves_left <= 0 else solver.decide(g, gauge, fever, fever_left, moves_left)
        except Exception as e:
            res = e
        self.root.after(0, lambda: self.show_result(res, n, fever, unknown, moves_left))

    def show_result(self, res, n, fever, unknown, moves_left):
        self.solving = False
        if not self.running:
            return
        label = '피버 5배' if fever else '평소'
        warn = f'  ※ 못 읽은 칸 {unknown}개' if unknown else ''
        if isinstance(res, Exception):
            self.status.config(text='계산 오류: ' + str(res), fg='#c22'); return
        if not res:
            self.highlight = []
            self.redraw()
            text = '이동 횟수를 다 썼어요. 새 게임이면 [새 게임(50)]을 누르세요.' if moves_left <= 0 \
                else f'[{label}] 둘 수 있는 수가 안 보여요.'
            self.status.config(text=text + warn, fg='#c60'); return
        act, cnt, used, why = res
        if act[0] == 'tap':
            r, c = act[1]
            self.highlight = [act[1]]
            msg = f'[{label}] {r+1}줄 {c+1}칸 아이템 누르기 → {cnt}개'
        else:
            (r, c), (r2, c2) = act[1], act[2]
            self.highlight = [act[1], act[2]]
            d = '오른쪽' if c2 > c else '아래'
            msg = f'[{label}] {r+1}줄 {c+1}칸 ↔ {d} 칸 바꾸기 → {cnt}개'
        self.redraw()
        self.status.config(text=msg + warn + '\n' + why, fg='#1a5' if not unknown else '#c60')

    # ---------- 업데이트 ----------
    def set_update_url(self):
        top = tk.Toplevel(self.root); top.title('업데이트 주소'); top.attributes('-topmost', True)
        tk.Label(top, text='새 버전을 받아올 주소 (version.json이 있는 폴더 주소)').pack(padx=10, pady=6)
        e = tk.Entry(top, width=70); e.pack(padx=10); e.insert(0, self.cfg.get('update_url', DEFAULT_UPDATE_URL))

        def ok():
            self.cfg['update_url'] = e.get().strip(); save_config(self.cfg); top.destroy()
        tk.Button(top, text='저장', command=ok).pack(pady=6)

    def check_update(self, silent=False):
        url = self.cfg.get('update_url', DEFAULT_UPDATE_URL)
        if not url:
            if not silent:
                messagebox.showinfo('업데이트', '업데이트 주소가 아직 없어요. [업데이트 주소]에 넣어주세요.')
            return

        def work():
            try:
                info = updater.check(url)
            except Exception as e:
                info = e
            self.root.after(0, lambda: self.after_check(info, url, silent))
        threading.Thread(target=work, daemon=True).start()

    def after_check(self, info, url, silent):
        if isinstance(info, Exception):
            if not silent:
                messagebox.showerror('업데이트', '확인 실패: ' + str(info))
            return
        if not info:
            if not silent:
                messagebox.showinfo('업데이트', '최신 버전이에요. (v' + updater.local_version() + ')')
            return
        ver, notes, files = info
        if messagebox.askyesno('업데이트', f'새 버전 v{ver}이 있어요.\n\n{notes}\n\n지금 업데이트할까요?'):
            try:
                updater.install(url, files)
                messagebox.showinfo('업데이트', '업데이트 완료! 프로그램을 다시 시작합니다.')
                self.sct.close()
                updater.restart()
            except Exception as e:
                messagebox.showerror('업데이트', '업데이트 실패 (원래 버전 그대로예요): ' + str(e))

    def run(self):
        self.root.mainloop()


if __name__ == '__main__':
    App().run()
