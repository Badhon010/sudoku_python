import tkinter as tk
from tkinter import ttk, messagebox
import random
import copy
import time
import sqlite3
import os
from datetime import datetime,timezone


# ----------------------------
# Utilities: Sudoku Gen/Solve
# ----------------------------
def generate(difficulty='medium'):
    base = 3
    side = base * base

    def pattern(r, c): return (base * (r % base) + r // base + c) % side
    def shuffle(s): return random.sample(s, len(s))

    rBase = range(base)
    rows = [g * base + r for g in shuffle(rBase) for r in shuffle(rBase)]
    cols = [g * base + c for g in shuffle(rBase) for c in shuffle(rBase)]
    nums = shuffle(range(1, side + 1))

    solution = [[nums[pattern(r, c)] for c in cols] for r in rows]

    d = str(difficulty).strip().lower()
    if d in ('e', 'easy'):
        empties = random.randint(35, 45)
    elif d in ('m', 'medium'):
        empties = random.randint(46, 54)
    elif d in ('h', 'hard'):
        empties = random.randint(55, 64)
    else:
        raise ValueError("Difficulty must be easy/medium/hard")

    puzzle = copy.deepcopy(solution)
    positions = list(range(side * side))
    for p in random.sample(positions, empties):
        puzzle[p // side][p % side] = 0

    return puzzle, solution

def grid_to_string(grid):
    return ''.join(str(cell) for row in grid for cell in row)

def string_to_grid(s):
    s = ''.join(s.split())
    if len(s) != 81:
        raise ValueError("Puzzle string must have 81 characters")
    grid = []
    for i, ch in enumerate(s):
        if ch in '0.':
            v = 0
        elif ch in '123456789':
            v = int(ch)
        else:
            raise ValueError(f"Invalid character at position {i+1}: {ch}")
        if i % 9 == 0:
            grid.append([])
        grid[-1].append(v)
    return grid

def is_valid_placement(grid, r, c, val):
    # Row and column
    for i in range(9):
        if grid[r][i] == val: return False
        if grid[i][c] == val: return False
    # Box
    br, bc = (r // 3) * 3, (c // 3) * 3
    for rr in range(br, br + 3):
        for cc in range(bc, bc + 3):
            if grid[rr][cc] == val:
                return False
    return True

def solve_sudoku(grid):
    # Backtracking solver. Returns solved grid or None.
    g = copy.deepcopy(grid)

    def find_empty(gd):
        for rr in range(9):
            for cc in range(9):
                if gd[rr][cc] == 0:
                    return rr, cc
        return None

    def backtrack():
        loc = find_empty(g)
        if not loc:
            return True
        r, c = loc
        for n in range(1, 10):
            if is_valid_placement(g, r, c, n):
                g[r][c] = n
                if backtrack():
                    return True
                g[r][c] = 0
        return False

    if backtrack():
        return g
    return None

# ----------------------------
# Database Layer (SQLite)
# ----------------------------
class SudokuDB:
    def __init__(self, db_path='sudoku.db'):
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        cur = self.conn.cursor()
        cur.execute("""
        create table if not exists settings(
            key text primary key,
            value text
        )
        """)
        cur.execute("""
        create table if not exists games(
            id integer primary key autoincrement,
            username text,
            started_at text,
            finished_at text,
            duration_seconds integer default 0,
            difficulty text,
            result text, -- in-progress, solved, revealed, abandoned
            moves integer default 0,
            puzzle text,
            solution text,
            puzzle_current text
        )
        """)
        self.conn.commit()

    def get_setting(self, key, default=''):
        cur = self.conn.cursor()
        cur.execute("select value from settings where key=?", (key,))
        row = cur.fetchone()
        return row['value'] if row else default

    def set_setting(self, key, value):
        cur = self.conn.cursor()
        cur.execute("insert into settings(key,value) values(?,?) on conflict(key) do update set value=excluded.value", (key, value))
        self.conn.commit()

    def start_game(self, username, difficulty, puzzle_str, solution_str):
        cur = self.conn.cursor()
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        cur.execute("""
            insert into games(username, started_at, difficulty, result, puzzle, solution, puzzle_current)
            values(?,?,?,?,?,?,?)
        """, (username, now, difficulty, 'in-progress', puzzle_str, solution_str, puzzle_str))
        self.conn.commit()
        return cur.lastrowid

    def update_snapshot(self, game_id, duration_seconds, moves, puzzle_current):
        cur = self.conn.cursor()
        cur.execute("""
            update games
               set duration_seconds=?,
                   moves=?,
                   puzzle_current=?
             where id=?
        """, (duration_seconds, moves, puzzle_current, game_id))
        self.conn.commit()

    def finish_game(self, game_id, result, duration_seconds, moves, puzzle_current=None):
        cur = self.conn.cursor()
        now = datetime.utcnow().isoformat(timespec='seconds')
        if puzzle_current is None:
            cur.execute("""
                update games
                   set finished_at=?, duration_seconds=?, result=?, moves=?
                 where id=?
            """, (now, duration_seconds, result, moves, game_id))
        else:
            cur.execute("""
                update games
                   set finished_at=?, duration_seconds=?, result=?, moves=?, puzzle_current=?
                 where id=?
            """, (now, duration_seconds, result, moves, puzzle_current, game_id))
        self.conn.commit()

    def fetch_games(self, limit=200):
        cur = self.conn.cursor()
        cur.execute("""
            select id, username, started_at, finished_at, difficulty, result,
                   duration_seconds, moves, puzzle, solution, puzzle_current
              from games
          order by id desc
             limit ?
        """, (limit,))
        return cur.fetchall()

    def get_game(self, game_id):
        cur = self.conn.cursor()
        cur.execute("""
            select id, username, started_at, finished_at, difficulty, result,
                   duration_seconds, moves, puzzle, solution, puzzle_current
              from games
             where id=?
        """, (game_id,))
        return cur.fetchone()

    def clear_games(self):
        cur = self.conn.cursor()
        cur.execute("delete from games")
        self.conn.commit()

    def delete_game(self, game_id: int):
        cur = self.conn.cursor()
        cur.execute("DELETE FROM games WHERE id = ?", (game_id,))
        self.conn.commit()


# ----------------------------
# Main App and Pages
# ----------------------------
class SudokuApp(tk.Tk):
    def __init__(self):
        super().__init__()

        # --- Basic Window Config ---
        self.title("🧩 Sudoku Game")
        self.geometry("1100x650")  # Wider, slightly shorter
        self.minsize(1000, 600)
        self.configure(bg="#1a1a2e")

        try:
            self.iconbitmap('sudoku.ico')
        except Exception:
            pass

        # --- Theme Colors ---
        self.colors = {
            'bg': '#1a1a2e',
            'secondary_bg': '#16213e',
            'accent': '#0f3460',
            'primary': '#e94560',
            'success': '#2ecc71',
            'warning': '#f39c12',
            'error': '#e74c3c',
            'text': '#ecf0f1',
            'text_dark': '#2c3e50',
            'cell_bg': '#ffffff',
            'cell_given': '#e8f4f8',
            'cell_wrong': '#fadbd8',
            'cell_correct': '#d5f4e6',
        }

        # --- Theme Setup ---
        style = ttk.Style(self)
        try:
            style.theme_use('clam')
        except Exception:
            pass

        style.configure('TButton', font=('Segoe UI', 10, 'bold'), padding=8)
        style.configure('Accent.TButton',
                        background=self.colors['primary'],
                        foreground='white')
        style.map('Accent.TButton',
                  background=[('active', '#c53b50')],
                  foreground=[('active', 'white')])
        style.configure('Header.TLabel',
                        font=('Segoe UI', 20, 'bold'),
                        foreground=self.colors['primary'],
                        background=self.colors['secondary_bg'])

        # --- Database + User ---
        try:
            self.db = SudokuDB()
            self.username = tk.StringVar(value=self.db.get_setting('username', 'Player'))
        except Exception:
            self.db = None
            self.username = tk.StringVar(value='Guest')

        # --- Layout ---
        self._build_header()

        # --- Center container ---
        self.container = tk.Frame(self, bg=self.colors['bg'])
        self.container.pack(expand=True)
        self.container.pack_propagate(False)
        self.container.update_idletasks()

        # Center contents vertically + horizontally
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

        # --- Pages ---
        self.pages = {}
        for Page in (HomePage, GamePage, CustomPage, HistoryPage, SettingsPage):
            name = Page.__name__
            frame = Page(parent=self.container, app=self)
            self.pages[name] = frame
            frame.grid(row=0, column=0, sticky='nsew')

        self.active_page = None
        self.show_page('HomePage')

    # --------------------------------------------------------
    # HEADER + NAVIGATION BAR
    # --------------------------------------------------------
    def _build_header(self):
        header = tk.Frame(self, bg=self.colors['secondary_bg'], height=55)  # smaller height
        header.pack(side='top', fill='x')
        header.pack_propagate(False)

        # Title
        title = ttk.Label(header, text="🧩 SUDOKU GAME", style='Header.TLabel')
        title.pack(side='left', padx=18)

        # User info (optional)
        user_frame = tk.Frame(header, bg=self.colors['secondary_bg'])
        user_frame.pack(side='right', padx=14)
        ttk.Label(user_frame,
                  textvariable=self.username,
                  background=self.colors['secondary_bg'],
                  foreground='#ffffff',
                  font=('Segoe UI', 11, 'bold')).pack(side='left', padx=(0, 10))

        # Navigation bar
        self.nav_frame = tk.Frame(header, bg=self.colors['secondary_bg'])
        self.nav_frame.pack(side='right', padx=10)

        self.nav_buttons = {}
        for txt, page in [
            ("🏠 Home", 'HomePage'),
            ("🎮 Play", 'GamePage'),
            ("🧠 Custom", 'CustomPage'),
            ("📜 History", 'HistoryPage'),
            ("⚙️ Settings", 'SettingsPage')
        ]:
            btn = tk.Label(
                self.nav_frame,
                text=txt,
                font=('Segoe UI', 10, 'bold'),
                bg=self.colors['secondary_bg'],
                fg='#dcdcdc',
                padx=14, pady=8,
                cursor='hand2'
            )
            btn.pack(side='left', padx=6)
            btn.bind("<Button-1>", lambda e, p=page: self.show_page(p))
            btn.bind("<Enter>", lambda e, b=btn: b.config(fg=self.colors['primary']))
            btn.bind("<Leave>", lambda e, b=btn: b.config(
                fg=self.colors['primary'] if self.active_page == b.cget('text').split()[1] else '#dcdcdc'))
            self.nav_buttons[page] = btn

    # --------------------------------------------------------
    # PAGE SWITCHING
    # --------------------------------------------------------
    def show_page(self, name):
        """Show one of the main pages."""
        frame = self.pages[name]
        frame.tkraise()
        self.active_page = name
        if hasattr(frame, 'on_show'):
            frame.on_show()
# ----------------------------
# Page: Home
# ----------------------------
class HomePage(tk.Frame):
    def __init__(self, parent, app: SudokuApp):
        super().__init__(parent, bg=app.colors['bg'])
        self.app = app

        # Welcome
        banner = tk.Frame(self, bg=app.colors['secondary_bg'])
        banner.pack(fill='x', pady=20, padx=20)
        tk.Label(banner, text="Welcome to Sudoku Game", font=('Segoe UI', 22, 'bold'),
                 bg=app.colors['secondary_bg'], fg=app.colors['text']).pack(padx=14, pady=14)
        tk.Label(self, text="Play, create custom puzzles, track your history, and resume where you left off.",
                 bg=app.colors['bg'], fg=app.colors['text'], font=('Segoe UI', 12)).pack(pady=6)

        # Quick start controls
        controls = tk.Frame(self, bg=app.colors['bg'])
        controls.pack(pady=18)

        tk.Label(controls, text="Difficulty:", bg=app.colors['bg'], fg=app.colors['text'], font=('Segoe UI', 11)).pack(side='left', padx=(0,6))
        self.difficulty = tk.StringVar(value='medium')
        diff_cb = ttk.Combobox(controls, textvariable=self.difficulty, values=['easy', 'medium', 'hard'],
                               state='readonly', width=10)
        diff_cb.pack(side='left', padx=6)

        play_btn = ttk.Button(controls, text="▶ Play Now", style='Accent.TButton',
                              command=self.start_game)
        play_btn.pack(side='left', padx=10)

        custom_btn = ttk.Button(controls, text="✎ Custom Puzzle", command=lambda: app.show_page('CustomPage'))
        custom_btn.pack(side='left', padx=10)

        # Footer
        tk.Label(self, text="Tip: Use arrow keys to move between cells. Press Check to validate.",
                 bg=app.colors['bg'], fg='#b7c4d3', font=('Segoe UI', 10)).pack(pady=20)

    def start_game(self):
        # Start a fresh generated puzzle and switch to game page
        page: GamePage = self.app.pages['GamePage']
        page.start_new_game(self.difficulty.get())
        self.app.show_page('GamePage')

    def on_show(self):
        pass

# ----------------------------
# Page: Game (Play)
# ----------------------------
class GamePage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=app.colors['bg'])
        self.app = app
        
        # Core data
        self.entries = [[None]*9 for _ in range(9)]
        self.notes_frames = [[None for _ in range(9)] for _ in range(9)]
        self.puzzle = None
        self.solution = None
        self.user_grid = None
        self.current_game_id = None
        
        # State
        self.difficulty = tk.StringVar(value='medium')
        self.timer_var = tk.StringVar(value="⏱️ 00:00")
        self.status_var = tk.StringVar(value="Ready")
        self.notes_mode = tk.BooleanVar(value=False)
        self.moves = 0
        self.timer_running = False
        self.start_time = 0
        self.elapsed_seconds = 0
        self.paused = False
        self.pause_overlay = None
        
        # Fonts
        self.normal_font = ('Consolas', 18, 'bold')
        self.notes_font = ('Consolas', 9)
        
        self._build_ui()
        self._setup_keybindings()
    
    def _build_ui(self):
        # Top controls bar
        top = tk.Frame(self, bg=self.app.colors['bg'])
        top.pack(fill='x', padx=16, pady=10)
        
        # Difficulty selector
        diff_frame = tk.Frame(top, bg=self.app.colors['accent'])
        diff_frame.pack(side='left', padx=6, ipadx=8, ipady=4)
        tk.Label(diff_frame, text="Difficulty:", bg=self.app.colors['accent'], 
                fg='white', font=('Segoe UI', 10, 'bold')).pack(side='left', padx=(0,6))
        self.diff_cb = ttk.Combobox(diff_frame, textvariable=self.difficulty,
                                    values=['easy', 'medium', 'hard'], 
                                    state='readonly', width=10)
        self.diff_cb.pack(side='left')
        self.diff_cb.bind("<<ComboboxSelected>>", 
                         lambda e: self.start_new_game(self.difficulty.get()))
        
        # Timer display
        timer_frame = tk.Frame(top, bg=self.app.colors['secondary_bg'])
        timer_frame.pack(side='left', padx=8, ipadx=10, ipady=3)
        tk.Label(timer_frame, textvariable=self.timer_var, font=('Segoe UI', 12, 'bold'),
                bg=self.app.colors['secondary_bg'], fg='#ffcc00').pack()
        
        # Action buttons
        def mk_btn(text, cmd, accent=False):
            style = 'Accent.TButton' if accent else 'TButton'
            return ttk.Button(top, text=text, command=cmd, style=style)
        
        self.btn_new = mk_btn("🆕 New", lambda: self.start_new_game(self.difficulty.get()), True)
        self.btn_new.pack(side='left', padx=6)
        
        self.btn_check = mk_btn("✓ Check", self.check_solution)
        self.btn_check.pack(side='left', padx=6)
        
        self.btn_solve = mk_btn("💡 Solve", self.reveal_solution)
        self.btn_solve.pack(side='left', padx=6)
        
        self.btn_reset = mk_btn("↺ Reset", self.reset_user_entries)
        self.btn_reset.pack(side='left', padx=6)
        
        self.btn_save = mk_btn("💾 Save", self.save_snapshot)
        self.btn_save.pack(side='left', padx=6)
        
        self.btn_pause = mk_btn("⏸️ Pause", self.toggle_pause)
        self.btn_pause.pack(side='left', padx=6)
        
        # Notes mode toggle
        self.notes_cb = ttk.Checkbutton(top, text="Notes", variable=self.notes_mode)
        self.notes_cb.pack(side='left', padx=8)
        
        # Status bar
        self.status_frame = tk.Frame(self, bg=self.app.colors['accent'], height=32)
        self.status_frame.pack(fill='x', padx=16, pady=8)
        self.status_frame.pack_propagate(False)
        
        self.status_label = tk.Label(self.status_frame, textvariable=self.status_var,
                                     font=('Segoe UI', 10, 'bold'),
                                     bg=self.app.colors['accent'], fg='white',
                                     anchor='w', padx=10)
        self.status_label.pack(fill='both', expand=True)
        self._status_default_bg = self.app.colors['accent']
        self._status_reset_job = None
        
        # Board container
        self.board_holder = tk.Frame(self, bg=self.app.colors['bg'])
        self.board_holder.pack(expand=True, fill='both', padx=0, pady=6)
        self.board_frame = None
    
    def _setup_keybindings(self):
        self.bind_all('<Escape>', lambda e: self.toggle_pause())
        self.bind_all('<Control-n>', lambda e: self.notes_mode.set(not self.notes_mode.get()))
    
    # ==================== TIMER ====================
    
    def start_timer(self):
        self.start_time = time.time() - self.elapsed_seconds
        self.timer_running = True
        self._update_timer()
    
    def stop_timer(self):
        self.timer_running = False
    
    def reset_timer(self):
        self.elapsed_seconds = 0
        self.timer_var.set("⏱️ 00:00")
    
    def _update_timer(self):
        if self.timer_running:
            self.elapsed_seconds = int(time.time() - self.start_time)
            m, s = divmod(self.elapsed_seconds, 60)
            self.timer_var.set(f"⏱️ {m:02d}:{s:02d}")
            self.after(1000, self._update_timer)
    
    # ==================== UI HELPERS ====================
    
    def update_status(self, message, color=None):
        self.status_var.set(message)
        if self._status_reset_job:
            self.after_cancel(self._status_reset_job)
            self._status_reset_job = None
        
        if color:
            self.status_frame.config(bg=color)
            self.status_label.config(bg=color)
            self._status_reset_job = self.after(2000, self._reset_status_color)
    
    def _reset_status_color(self):
        self.status_frame.config(bg=self._status_default_bg)
        self.status_label.config(bg=self._status_default_bg)
        self._status_reset_job = None
    
    def _clear_board(self):
        for w in self.board_holder.winfo_children():
            w.destroy()
        self.entries = [[None]*9 for _ in range(9)]
        self.notes_frames = [[None]*9 for _ in range(9)]
        self.board_frame = None
    
    def _build_board(self):
        self.cell_frames = [[None for _ in range(9)] for _ in range(9)]
        self.entries = [[None for _ in range(9)] for _ in range(9)]
        self.notes_frames = [[None for _ in range(9)] for _ in range(9)]
        CELL = 48
        board_frame = tk.Frame(self.board_holder, bg=self.app.colors['bg'])
        board_frame.pack(expand=True)
        self.board_frame = board_frame

        for br in range(3):
            for bc in range(3):
                block = tk.Frame(board_frame, bg='#000000')
                block.grid(row=br, column=bc, padx=2, pady=2)
                inner = tk.Frame(block, bg='#000000')
                inner.pack(padx=0, pady=0)

                for r in range(3):
                    for c in range(3):
                        rr = br * 3 + r
                        cc = bc * 3 + c

                        # Cell container
                        cell_frame = tk.Frame(inner, width=CELL, height=CELL,
                                            bg=self.app.colors['cell_bg'],
                                            highlightthickness=0)
                        cell_frame.grid(row=r, column=c, padx=1, pady=1)
                        cell_frame.pack_propagate(False)
                        self.cell_frames[rr][cc] = cell_frame

                        # Entry field (hidden cursor)
                        e = tk.Entry(
                            cell_frame,
                            font=self.normal_font,
                            justify='center',
                            relief='flat',
                            bd=0,
                            fg=self.app.colors['text_dark'],
                            bg=self.app.colors['cell_bg'],
                            insertbackground=self.app.colors['cell_given']
                        )
                        e.pack(fill='both', expand=True)
                        e.config(insertwidth=0)  # hide text cursor completely

                        # Notes overlay
                        nf = tk.Frame(cell_frame, bg=self.app.colors['cell_bg'])
                        nf.place(relx=0, rely=0, relwidth=1, relheight=1)
                        nf.lower()
                        nf.bind('<Button-1>', lambda ev, entry=e: entry.focus_set())

                        self.entries[rr][cc] = e
                        self.notes_frames[rr][cc] = nf

                        vcmd = (self.register(self._validate_input), '%P')
                        e.config(validate='key', validatecommand=vcmd)

                        # Key bindings
                        e.bind('<Up>', lambda ev, r=rr, c=cc: self._move_focus(r, c, -1, 0))
                        e.bind('<Down>', lambda ev, r=rr, c=cc: self._move_focus(r, c, 1, 0))
                        e.bind('<Left>', lambda ev, r=rr, c=cc: self._move_focus(r, c, 0, -1))
                        e.bind('<Right>', lambda ev, r=rr, c=cc: self._move_focus(r, c, 0, 1))
                        e.bind('<KeyRelease>', lambda ev, r=rr, c=cc: self._on_key_change(r, c, ev))
                        e.bind('<FocusIn>', lambda ev, r=rr, c=cc: self._highlight_related(r, c))
                        e.bind('<FocusOut>', lambda ev: self._clear_highlight())

        # Fill puzzle
        for r in range(9):
            for c in range(9):
                e = self.entries[r][c]
                v_given = self.puzzle[r][c]
                v_user = self.user_grid[r][c] if self.user_grid else 0

                if v_given != 0:
                    e.delete(0, 'end')
                    e.insert(0, str(v_given))
                    e.config(state='disabled',
                            disabledforeground='#1a5490',
                            disabledbackground=self.app.colors['cell_given'],
                            font=self.normal_font)
                else:
                    e.config(bg=self.app.colors['cell_bg'], font=self.normal_font)
                    e.delete(0, 'end')
                    if v_user != 0:
                        e.insert(0, str(v_user))

    def _validate_input(self, proposed):
        if not proposed:
            return True
        if len(proposed) > 17:
            return False
        return all(ch in ' 123456789' for ch in proposed)
    
    def _on_key_change(self, r, c, ev=None):
        if self.paused:
            return 'break'

        e = self.entries[r][c]
        nf = self.notes_frames[r][c]

        if str(e['state']) == 'disabled':
            return

        # ---------- BACKSPACE / DELETE ----------
        if ev and ev.keysym in ('BackSpace', 'Delete'):
            e.delete(0, 'end')
            for w in nf.winfo_children():
                w.destroy()
            nf.lower()
            e.config(fg=self.app.colors['text_dark'])
            return

        raw = e.get()
        digits = [ch for ch in raw if ch in '123456789']

        # ---------- NOTES MODE ----------
        if self.notes_mode.get():
            nf.lift()

            # Get existing notes
            current_notes = {
                lbl.cget('text')
                for lbl in nf.winfo_children()
                if lbl.cget('text').isdigit()
            }

            # Toggle typed digits: add if missing, remove if exists
            for d in digits:
                if d in current_notes:
                    current_notes.remove(d)
                else:
                    current_notes.add(d)

            # Clear entry and old note labels
            e.delete(0, 'end')
            for w in nf.winfo_children():
                w.destroy()

            # Keep entry visible with a small cursor indicator
            e.insert(0, '\u2009')
            e.icursor(0)

            # Display updated notes sorted
            order = '123456789'
            sorted_notes = sorted(current_notes, key=lambda d: order.index(d))

            for d in sorted_notes:
                pos = int(d) - 1
                row, col = divmod(pos, 3)
                lbl = tk.Label(
                    nf,
                    text=d,
                    font=self.notes_font,
                    bg=self.app.colors['cell_bg'],
                    fg=self.app.colors['text_dark']
                )
                lbl.place(relx=col/3, rely=row/3, relwidth=1/3, relheight=1/3)
                lbl.bind('<Button-1>', lambda ev, entry=e: entry.focus_set())

            # Prevent default Entry processing
            return 'break'

        # ---------- NORMAL MODE ----------
        else:
            # If no new digit typed, do not destroy notes
            if not digits:
                return

            nf.lower()
            for w in nf.winfo_children():
                w.destroy()

            last = digits[-1]
            e.delete(0, 'end')
            e.insert(0, last)
            e.config(font=self.normal_font, fg=self.app.colors['text_dark'])
            self.moves += 1

    def _move_focus(self, r, c, dr, dc):
        nr, nc = r + dr, c + dc
        attempts = 0

        while attempts < 81:
            if not (0 <= nr < 9 and 0 <= nc < 9):
                return

            e = self.entries[nr][nc]
            if e and str(e['state']) != 'disabled':
                e.focus_set()
                e.icursor(tk.END)
                # Do not trigger key event; focus only
                return

            nr += dr
            nc += dc
            attempts += 1

    def _highlight_related(self, r, c):
        """
        Highlight related row/column/block, and make focused cell clearly boxed.
        Works for both normal and note cells.
        """
        normal_bg = self.app.colors['cell_bg']
        related_bg = '#f1f7ff'
        focus_border = '#2196f3'

        # Reset all first
        for rr in range(9):
            for cc in range(9):
                cell_frame = self.cell_frames[rr][cc]
                e = self.entries[rr][cc]
                nf = self.notes_frames[rr][cc]

                if str(e['state']) == 'disabled':
                    cell_frame.config(bg=self.app.colors['cell_given'], highlightthickness=0)
                    e.config(bg=self.app.colors['cell_given'])
                    nf.config(bg=self.app.colors['cell_given'])
                else:
                    cell_frame.config(bg=normal_bg, highlightthickness=0)
                    e.config(bg=normal_bg)
                    nf.config(bg=normal_bg)

        # Apply highlights
        for rr in range(9):
            for cc in range(9):
                e = self.entries[rr][cc]
                nf = self.notes_frames[rr][cc]
                cell_frame = self.cell_frames[rr][cc]

                if rr == r or cc == c or (rr // 3 == r // 3 and cc // 3 == c // 3):
                    if str(e['state']) != 'disabled':
                        cell_frame.config(bg=related_bg)
                        e.config(bg=related_bg)
                        nf.config(bg=related_bg)

        # Focused cell border
        focused_frame = self.cell_frames[r][c]
        focused_entry = self.entries[r][c]
        focused_nf = self.notes_frames[r][c]
        if str(focused_entry['state']) != 'disabled':
            focused_frame.config(highlightthickness=2, highlightbackground=focus_border)
    
    def _clear_highlight(self):
        normal_bg = self.app.colors['cell_bg']
        for rr in range(9):
            for cc in range(9):
                cell_frame = self.cell_frames[rr][cc]
                e = self.entries[rr][cc]
                nf = self.notes_frames[rr][cc]

                if str(e['state']) == 'disabled':
                    cell_frame.config(bg=self.app.colors['cell_given'], highlightthickness=0)
                    e.config(bg=self.app.colors['cell_given'])
                    nf.config(bg=self.app.colors['cell_given'])
                else:
                    cell_frame.config(bg=normal_bg, highlightthickness=0)
                    e.config(bg=normal_bg)
                    nf.config(bg=normal_bg)

    def get_user_grid(self):
        grid = [[0]*9 for _ in range(9)]
        for r in range(9):
            for c in range(9):
                e = self.entries[r][c]
                txt = e.get().strip()
                
                if str(e['state']) == 'disabled':
                    grid[r][c] = int(txt) if txt.isdigit() else 0
                else:
                    # Only single visible digit counts
                    digits = [ch for ch in txt if ch in '123456789']
                    grid[r][c] = int(digits[0]) if len(digits) == 1 else 0
        return grid
    
    # ==================== GAME FLOW ====================
    
    def on_show(self):
        if self.puzzle is None:
            self.start_new_game(self.difficulty.get())
    
    def start_new_game(self, difficulty):
        try:
            puzzle, solution = generate(difficulty)
        except ValueError as e:
            messagebox.showerror("Invalid Difficulty", str(e))
            return
        self._start_game_internal(difficulty, puzzle, solution, user_grid=None, resume=None)
    
    def start_from_custom(self, puzzle, solution):
        self._start_game_internal('custom', puzzle, solution, user_grid=None, resume=None)
    
    def resume_game(self, game_row):
        puzzle = string_to_grid(game_row['puzzle'])
        solution = string_to_grid(game_row['solution'])
        user_grid = string_to_grid(game_row['puzzle_current']) if game_row['puzzle_current'] else None
        self._start_game_internal(game_row['difficulty'], puzzle, solution, 
                                 user_grid=user_grid, resume=game_row)
    
    def _start_game_internal(self, difficulty, puzzle, solution, user_grid=None, resume=None):

        self._force_unpause()
        self.stop_timer()
        self.reset_timer()
        self.moves = 0
        self.difficulty.set(difficulty)
        self.puzzle = puzzle
        self.solution = solution
        self.user_grid = user_grid
        
        self._clear_board()
        self._build_board()
        
        if resume is None:
            puzzle_str = grid_to_string(puzzle)
            solution_str = grid_to_string(solution)
            self.current_game_id = self.app.db.start_game(
                self.app.username.get(), difficulty, puzzle_str, solution_str)
            self.elapsed_seconds = 0
        else:
            self.current_game_id = resume['id']
            self.elapsed_seconds = resume['duration_seconds'] or 0
        
        self.start_timer()
        self.update_status("New puzzle loaded! Timer started ⏱️")
    
    def reset_user_entries(self):
        if self.paused:
            return
        
        for r in range(9):
            for c in range(9):
                e = self.entries[r][c]
                if str(e['state']) != 'disabled':
                    e.delete(0, 'end')
                    e.config(bg=self.app.colors['cell_bg'], 
                           font=self.normal_font, 
                           fg=self.app.colors['text_dark'])
                    nf = self.notes_frames[r][c]
                    for w in nf.winfo_children():
                        w.destroy()
                    nf.lower()
        
        self.moves = 0
        self.reset_timer()
        self.start_timer()
        self.update_status("Board cleared. Timer restarted 🔄")
    
    def save_snapshot(self):
        if not self.current_game_id:
            return
        grid_now = self.get_user_grid()
        puzzle_current = grid_to_string(grid_now)
        self.app.db.update_snapshot(self.current_game_id, self.elapsed_seconds, 
                                   self.moves, puzzle_current)
        self.update_status("Progress saved 💾")
    
    def check_solution(self):
        if self.paused:
            return
        user = self.get_user_grid()
        wrong = 0
        empty = 0
        
        # Reset backgrounds
        for r in range(9):
            for c in range(9):
                e = self.entries[r][c]
                if str(e['state']) != 'disabled':
                    e.config(bg=self.app.colors['cell_bg'])
        
        # Check each cell
        for r in range(9):
            for c in range(9):
                if user[r][c] == 0:
                    empty += 1
                    continue
                
                e = self.entries[r][c]
                if str(e['state']) == 'disabled':
                    continue
                
                if user[r][c] != self.solution[r][c]:
                    wrong += 1
                    e.config(bg=self.app.colors['cell_wrong'])
                else:
                    e.config(bg=self.app.colors['cell_correct'])
        
        if wrong == 0 and empty == 0:
            self.stop_timer()
            self.update_status(f"🎉 Perfect! Solved in {self.timer_var.get()} 🎉")
            if self.current_game_id:
                self.app.db.finish_game(self.current_game_id, 'solved', 
                                      self.elapsed_seconds, self.moves,
                                      puzzle_current=grid_to_string(user))
            messagebox.showinfo("Congratulations!", 
                              f"You've solved the puzzle!\nTime: {self.timer_var.get()}")
        else:
            parts = []
            if empty:
                parts.append(f"{empty} empty")
            if wrong:
                parts.append(f"{wrong} wrong")
            self.update_status("⚠️ " + ", ".join(parts), 
                             self.app.colors.get('error', '#ff4444'))
    
    def reveal_solution(self):
        if self.paused:
            return
        self.stop_timer()
        
        for r in range(9):
            for c in range(9):
                e = self.entries[r][c]
                nf = self.notes_frames[r][c]
                
                # Clear notes
                for w in nf.winfo_children():
                    w.destroy()
                nf.lower()
                
                # Set solution
                e.config(state='normal')
                e.delete(0, 'end')
                e.insert(0, str(self.solution[r][c]))
                e.config(state='disabled',
                       disabledforeground='#0066cc',
                       disabledbackground='#cce5ff',
                       font=('Consolas', 20, 'bold'))
        
        self.update_status("💡 Solution revealed. Timer stopped.", 
                         self.app.colors.get('warning', '#ff9800'))
        
        if self.current_game_id:
            self.app.db.finish_game(self.current_game_id, 'revealed', 
                                  self.elapsed_seconds, self.moves,
                                  puzzle_current=grid_to_string(self.solution))
    
    # ==================== PAUSE/RESUME ====================
    
    def toggle_pause(self):
        if not self.puzzle:
            return
        
        if self.paused:
            # Resume
            self.paused = False
            self.hide_pause_overlay()
            self._set_controls_state('normal')
            self.start_timer()
            self.btn_pause.config(text="⏸️ Pause")
            self.update_status("Resumed ▶️")
        else:
            # Pause
            self.paused = True
            self.stop_timer()
            self.show_pause_overlay()
            self._set_controls_state('disabled')
            self.btn_pause.config(text="▶️ Resume")
            self.update_status("Paused. Timer stopped ⏸️")
    
    def show_pause_overlay(self):
        if self.pause_overlay and self.pause_overlay.winfo_exists():
            self.pause_overlay.lift()
            return
        
        self.pause_overlay = tk.Frame(self.board_holder, 
                                     bg=self.app.colors.get('bg', '#111111'))
        self.pause_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        
        inner = tk.Frame(self.pause_overlay, 
                        bg=self.app.colors.get('bg', '#111111'))
        inner.pack(expand=True)
        
        tk.Label(inner, text="⏸️ Paused", font=('Segoe UI', 28, 'bold'),
                bg=self.app.colors.get('bg', '#111111'),
                fg=self.app.colors.get('text_dark', 'white')).pack(pady=(0, 15))
        
        tk.Label(inner, text="Press Esc or click Resume to continue",
                font=('Segoe UI', 12),
                bg=self.app.colors.get('bg', '#111111'),
                fg=self.app.colors.get('text_dark', '#cccccc')).pack()
        
        self.pause_overlay.focus_set()
    
    def hide_pause_overlay(self):
        if self.pause_overlay:
            try:
                self.pause_overlay.destroy()
            except:
                pass
            self.pause_overlay = None
    
    def _set_controls_state(self, state):
        controls = [self.btn_new, self.btn_check, self.btn_solve, 
                   self.btn_reset, self.btn_save, self.diff_cb, self.notes_cb]
        
        for w in controls:
            try:
                w.config(state=state)
            except:
                pass
        
        # Pause button always active
        self.btn_pause.config(state='normal')
    
    def _force_unpause(self):
        if self.paused:
            self.paused = False
        self.hide_pause_overlay()
        self._set_controls_state('normal')
        self.btn_pause.config(text="⏸️ Pause")
# ----------------------------
# Page: Custom Puzzle
# ----------------------------
class CustomPage(tk.Frame):
    def __init__(self, parent, app: SudokuApp):
        super().__init__(parent, bg=app.colors['bg'])
        self.app = app

        tk.Label(self, text="Custom Puzzle", font=('Segoe UI', 18, 'bold'),
                 bg=app.colors['bg'], fg=app.colors['text']).pack(pady=(20,6))

        instructions = ("Paste 81 characters (0 or . for blanks), or 9 lines of 9 digits.\n"
                        "Example: 530070000600195000098000060800060003400803001700020006060000280000419005000080079")
        tk.Label(self, text=instructions, bg=app.colors['bg'], fg='#b7c4d3', font=('Segoe UI', 10)).pack(pady=(0,10))

        self.text = tk.Text(self, height=6, width=70, font=('Consolas', 12))
        self.text.pack(padx=16, pady=8)

        btns = tk.Frame(self, bg=app.colors['bg'])
        btns.pack(pady=8)
        ttk.Button(btns, text="Load into Game ▶", style='Accent.TButton', command=self.load_puzzle).pack(side='left', padx=6)
        ttk.Button(btns, text="Clear", command=lambda: self.text.delete('1.0', 'end')).pack(side='left', padx=6)

        tk.Label(self, text="Note: The app will attempt to solve your puzzle to enable checks/solve.",
                 bg=app.colors['bg'], fg='#b7c4d3', font=('Segoe UI', 9)).pack(pady=6)

    def on_show(self):
        pass

    def load_puzzle(self):
        raw = self.text.get('1.0', 'end').strip()
        if not raw:
            messagebox.showwarning("Empty", "Please paste a puzzle first.")
            return
        try:
            # Normalize input: if multiple lines, join
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            if len(lines) == 9 and all(len(ln) == 9 for ln in lines):
                s = ''.join('0' if ch in '. ' else ch for ln in lines for ch in ln)
            else:
                s = ''.join(ch for ch in raw if ch in '0123456789.')
            grid = string_to_grid(s)
        except Exception as e:
            messagebox.showerror("Invalid puzzle", str(e))
            return

        # Try solve (to get solution)
        sol = solve_sudoku(grid)
        if sol is None:
            messagebox.showerror("Unsolvable", "This puzzle does not have a valid solution.")
            return

        game_page: GamePage = self.app.pages['GamePage']
        game_page.start_from_custom(grid, sol)
        self.app.show_page('GamePage')
        messagebox.showinfo("Loaded", "Custom puzzle loaded! Good luck.")

# ----------------------------
# Page: History
# ----------------------------
class HistoryPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=app.colors['bg'])
        self.app = app

        # --- Top bar ---
        top = tk.Frame(self, bg=app.colors['bg'])
        top.pack(fill='x', padx=16, pady=10)

        tk.Label(
            top, text="History",
            font=('Segoe UI', 18, 'bold'),
            bg=app.colors['bg'],
            fg=app.colors['text']
        ).pack(side='left')

        btns = tk.Frame(top, bg=app.colors['bg'])
        btns.pack(side='right')

        ttk.Button(btns, text="Refresh", command=self.refresh).pack(side='left', padx=6)
        ttk.Button(btns, text="Resume ▶", style='Accent.TButton', command=self.resume_selected).pack(side='left', padx=6)
        ttk.Button(btns, text="Delete Selected 🗑", command=self.delete_selected).pack(side='left', padx=6)
        ttk.Button(btns, text="Clear All", command=self.clear_all).pack(side='left', padx=6)
        ttk.Button(btns, text="Select All", command=self.select_all).pack(side='left', padx=6)

        # --- Treeview setup ---
        cols = ('id', 'started_at', 'difficulty', 'result', 'duration', 'moves')
        self.tree = ttk.Treeview(
            self,
            columns=cols,
            show='headings',
            height=18,
            selectmode='extended'  # allow multiple selection
        )

        for col in cols:
            self.tree.heading(col, text=col.capitalize())
        self.tree.column('id', width=60, anchor='center')
        self.tree.column('started_at', width=160, anchor='center')
        self.tree.column('difficulty', width=90, anchor='center')
        self.tree.column('result', width=100, anchor='center')
        self.tree.column('duration', width=90, anchor='center')
        self.tree.column('moves', width=70, anchor='center')
        self.tree.pack(fill='both', expand=True, padx=16, pady=8)

        # Bind events
        self.tree.bind('<Double-1>', lambda e: self.resume_selected())
        self.tree.bind('<Control-a>', lambda e: self.select_all())  # Ctrl + A shortcut

        tk.Label(
            self,
            text="Tip: Double-click a game to resume. Use Ctrl or Shift to select multiple rows.",
            bg=app.colors['bg'], fg='#b7c4d3', font=('Segoe UI', 10)
        ).pack(pady=6)

    # --- Called when showing this page ---
    def on_show(self):
        self.refresh()

    # --- Refresh data from database ---
    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)

        rows = self.app.db.fetch_games(limit=300)
        rows.sort(key=lambda r: r['id'], reverse=True)

        for row in rows:
            dur = row['duration_seconds'] or 0
            m, s = divmod(dur, 60)
            self.tree.insert(
                '',
                'end',
                iid=row['id'],
                values=(
                    row['id'],
                    row['started_at'],
                    row['difficulty'],
                    row['result'],
                    f"{m:02d}:{s:02d}",
                    row['moves']
                )
            )

    # --- Resume selected game ---
    def resume_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select", "Please select a game to resume.")
            return

        gid = int(sel[0])
        row = self.app.db.get_game(gid)
        if not row:
            messagebox.showerror("Not found", "Selected game not found in database.")
            return

        game_page = self.app.pages['GamePage']
        game_page.resume_game(row)
        self.app.show_page('GamePage')

    # --- Delete selected games ---
    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select", "Please select one or more games to delete.")
            return

        if not messagebox.askyesno("Confirm", f"Delete {len(sel)} selected game(s)?"):
            return

        deleted = 0
        for gid in sel:
            try:
                self.app.db.delete_game(int(gid))
                deleted += 1
            except Exception as e:
                print("Delete error:", e)

        self.refresh()
        messagebox.showinfo("Done", f"Deleted {deleted} game(s).")

    # --- Clear all games ---
    def clear_all(self):
        if messagebox.askyesno("Confirm", "Delete ALL history? This cannot be undone."):
            self.app.db.clear_games()
            self.refresh()
            messagebox.showinfo("History Cleared", "All saved games have been deleted.")

    # --- Select all rows ---
    def select_all(self):
        self.tree.selection_set(self.tree.get_children())
# ----------------------------
# Page: Settings
# ----------------------------
class SettingsPage(tk.Frame):
    def __init__(self, parent, app: SudokuApp):
        super().__init__(parent, bg=app.colors['bg'])
        self.app = app

        tk.Label(self, text="Settings", font=('Segoe UI', 18, 'bold'),
                 bg=app.colors['bg'], fg=app.colors['text']).pack(pady=(20,10))

        form = tk.Frame(self, bg=app.colors['bg'])
        form.pack(pady=10)

        tk.Label(form, text="Username:", bg=app.colors['bg'], fg=app.colors['text'], font=('Segoe UI', 11)).grid(row=0, column=0, sticky='e', padx=8, pady=6)
        entry = ttk.Entry(form, textvariable=self.app.username, width=24)
        entry.grid(row=0, column=1, padx=8, pady=6)

        ttk.Button(self, text="Save Settings", style='Accent.TButton', command=self.save).pack(pady=12)

        info = tk.Frame(self, bg=app.colors['secondary_bg'])
        info.pack(padx=16, pady=16, fill='x')
        tk.Label(info, text=f"Database: {os.path.abspath(self.app.db.db_path)}",
                 bg=app.colors['secondary_bg'], fg=app.colors['text']).pack(padx=10, pady=10)

    def save(self):
        self.app.db.set_setting('username', self.app.username.get())
        messagebox.showinfo("Saved", "Settings saved.")

    def on_show(self):
        pass

# ----------------------------
# Run App
# ----------------------------
if __name__ == "__main__":
    app = SudokuApp()
    app.mainloop()