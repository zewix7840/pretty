import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import re
import sys
import os


try:
    import black
except Exception:
    black = None

try:
    import autopep8
except Exception:
    autopep8 = None


def simple_clean(text: str, max_blank: int = 1) -> str:
    """
    Минимально безопасная чистка:
      - табы -> 4 пробела
      - срез хвостовых пробелов
      - схлопывание подряд идущих пустых строк (до max_blank)
      - убирает пробелы ПЕРЕД , ) ] } : ;
      - убирает лишние пробелы ПОСЛЕ ( [ {
    Не трогает содержимое строк в кавычках.
    """
    out = []
    blank_run = 0
    for raw in text.splitlines():
        line = raw.replace("\t", "    ").rstrip()

        parts = re.split(
            r"((?:[rubfURBF]?)(?:'''(?:.|\n)*?'''|\"\"\"(?:.|\n)*?\"\"\"|'[^'\\]*(?:\\.[^'\\]*)*'|\"[^\"\\]*(?:\\.[^\"\\]*)*\"))",
            line,
        )

        def fix_code(seg: str) -> str:
            seg = re.sub(r"\s+([,\)\]\}\:\;])", r"\1", seg)
            seg = re.sub(r"([\(\[\{])\s+", r"\1", seg)
            return seg

        for i in range(0, len(parts), 2):
            parts[i] = fix_code(parts[i])
        line = "".join(parts)

        if line.strip() == "":
            blank_run += 1
            if blank_run > max_blank:
                continue
        else:
            blank_run = 0
        out.append(line)

    return ("\n".join(out)).rstrip() + "\n"


def create_black_mode(
    line_length: int,
    skip_string_normalization: bool,
    preview: bool,
    target_versions=None,
):
    if black is None:
        return None
    target_versions = target_versions or []
    try:
        Mode = getattr(black, "Mode", None)
        if Mode is not None:
            tvs = set()
            for tv in target_versions:
                name = str(tv).upper().replace(".", "")
                enum_member = getattr(black.TargetVersion, name, None)
                if enum_member:
                    tvs.add(enum_member)
            return Mode(
                line_length=line_length,
                string_normalization=not skip_string_normalization,
                target_versions=tvs,
                preview=preview,
            )
        FileMode = getattr(black, "FileMode")
        return FileMode(
            line_length=line_length,
            string_normalization=not skip_string_normalization,
        )
    except Exception:
        return None


def format_with_black(
    code: str, *, line_length: int, skip_norm: bool, preview: bool
) -> str | None:
    if black is None:
        return None
    try:
        mode = create_black_mode(line_length, skip_norm, preview)
        if mode is None:
            return None
        if hasattr(black, "format_str"):
            return black.format_str(code, mode=mode)
        return black.format_file_contents(code, fast=True, mode=mode)
    except Exception:
        return None


def format_with_autopep8(code: str, *, line_length: int, aggressive: int) -> str | None:
    if autopep8 is None:
        return None
    try:
        return autopep8.fix_code(
            code,
            options={
                "max_line_length": line_length,
                "aggressive": aggressive,
                "experimental": False,
            },
        )
    except Exception:
        return None


class BeautifyApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Python Code Beautifier (Tkinter)")
        self.geometry("1100x700")
        self.minsize(800, 500)

        self.filename = None

        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._build_status()

        self._bind_shortcuts()
        self._update_formatter_state()

    def _build_menu(self):
        menubar = tk.Menu(self)
        filem = tk.Menu(menubar, tearoff=0)
        filem.add_command(label="Open… (Ctrl+O)", command=self.open_file)
        filem.add_command(label="Save (Ctrl+S)", command=self.save_file)
        filem.add_command(label="Save As…", command=self.save_file_as)
        filem.add_separator()
        filem.add_command(label="Exit", command=self.destroy)
        menubar.add_cascade(label="File", menu=filem)

        runm = tk.Menu(menubar, tearoff=0)
        runm.add_command(label="Format (Ctrl+F)", command=self.format_code)
        menubar.add_cascade(label="Run", menu=runm)

        self.config(menu=menubar)

    def _build_toolbar(self):
        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(bar, text="Open", command=self.open_file).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(bar, text="Save", command=self.save_file).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Button(bar, text="Format", command=self.format_code).pack(side=tk.LEFT)

        ttk.Separator(bar, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=10)

        ttk.Label(bar, text="Line length:").pack(side=tk.LEFT)
        self.var_line_len = tk.IntVar(value=88)
        ttk.Spinbox(
            bar, from_=60, to=200, textvariable=self.var_line_len, width=5
        ).pack(side=tk.LEFT, padx=(4, 12))

        self.var_preview = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Black preview", variable=self.var_preview).pack(
            side=tk.LEFT, padx=(0, 12)
        )

        self.var_skip_norm = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Keep quotes", variable=self.var_skip_norm).pack(
            side=tk.LEFT, padx=(0, 12)
        )

        ttk.Label(bar, text="Aggressive (autopep8):").pack(side=tk.LEFT)
        self.var_aggr = tk.IntVar(value=1)
        ttk.Spinbox(bar, from_=0, to=2, textvariable=self.var_aggr, width=3).pack(
            side=tk.LEFT, padx=(4, 12)
        )

        ttk.Label(bar, text="Prefer:").pack(side=tk.LEFT)
        self.var_prefer = tk.StringVar(value="black")
        ttk.Combobox(
            bar,
            values=["black", "autopep8", "simple"],
            width=9,
            textvariable=self.var_prefer,
            state="readonly",
        ).pack(side=tk.LEFT)

    def _build_body(self):
        paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(paned)
        self.txt_in = tk.Text(left, wrap="none", undo=True)
        self._add_scrollbars(self.txt_in, left)
        ttk.Label(left, text="Input (Python code)").pack(anchor="w")
        self.txt_in.pack(fill=tk.BOTH, expand=True)
        paned.add(left, weight=1)

        right = ttk.Frame(paned)
        self.txt_out = tk.Text(right, wrap="none", undo=False, state="normal")
        self._add_scrollbars(self.txt_out, right)
        ttk.Label(right, text="Output (formatted)").pack(anchor="w")
        self.txt_out.pack(fill=tk.BOTH, expand=True)
        paned.add(right, weight=1)

        sample = "def  foo ( x , y ):\n\treturn  x +  y  \n\n\nprint( foo( 1 ,2 ) )\n"
        self.txt_in.insert("1.0", sample)

    def _add_scrollbars(self, text_widget, parent_frame):
        xscroll = ttk.Scrollbar(
            parent_frame, orient="horizontal", command=text_widget.xview
        )
        yscroll = ttk.Scrollbar(
            parent_frame, orient="vertical", command=text_widget.yview
        )
        text_widget.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
        xscroll.pack(side=tk.BOTTOM, fill=tk.X)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_status(self):
        self.status = tk.StringVar(
            value="Ready. black: {} | autopep8: {}".format(
                "OK" if black else "not installed",
                "OK" if autopep8 else "not installed",
            )
        )
        bar = ttk.Label(self, textvariable=self.status, anchor="w", padding=(8, 4))
        bar.pack(side=tk.BOTTOM, fill=tk.X)

    def _bind_shortcuts(self):
        self.bind("<Control-o>", lambda e: self.open_file())
        self.bind("<Control-s>", lambda e: self.save_file())
        self.bind("<Control-f>", lambda e: self.format_code())

    def _update_formatter_state(self, msg=""):
        info = f"black: {'OK' if black else 'not installed'} | autopep8: {'OK' if autopep8 else 'not installed'}"
        if msg:
            info = f"{msg}  |  {info}"
        self.status.set(info)

    def open_file(self):
        path = filedialog.askopenfilename(
            title="Open Python file",
            filetypes=[("Python files", "*.py"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                data = f.read()
            self.txt_in.delete("1.0", tk.END)
            self.txt_in.insert("1.0", data)
            self.filename = path
            self._update_formatter_state(f"Opened: {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror("Error", f"Can't open file:\n{e}")

    def save_file(self):
        if not self.filename:
            return self.save_file_as()
        try:
            data = self.txt_out.get("1.0", tk.END)
            with open(self.filename, "w", encoding="utf-8") as f:
                f.write(data)
            self._update_formatter_state(f"Saved: {os.path.basename(self.filename)}")
        except Exception as e:
            messagebox.showerror("Error", f"Can't save file:\n{e}")

    def save_file_as(self):
        path = filedialog.asksaveasfilename(
            title="Save As",
            defaultextension=".py",
            filetypes=[("Python files", "*.py"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            data = self.txt_out.get("1.0", tk.END)
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
            self.filename = path
            self._update_formatter_state(f"Saved As: {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror("Error", f"Can't save file:\n{e}")

    def format_code(self):
        code = self.txt_in.get("1.0", tk.END)
        line_len = max(60, int(self.var_line_len.get()))
        preview = bool(self.var_preview.get())
        skip_norm = bool(self.var_skip_norm.get())
        aggr = int(self.var_aggr.get())
        prefer = self.var_prefer.get()

        order = {
            "black": ("black", "autopep8", "simple"),
            "autopep8": ("autopep8", "black", "simple"),
            "simple": ("simple",),
        }[prefer]

        used = None
        result = None

        for tool in order:
            if tool == "black":
                result = format_with_black(
                    code, line_length=line_len, skip_norm=skip_norm, preview=preview
                )
                if result is not None:
                    used = "black"
                    break
            elif tool == "autopep8":
                result = format_with_autopep8(
                    code, line_length=line_len, aggressive=aggr
                )
                if result is not None:
                    used = "autopep8"
                    break
            else:
                result = simple_clean(code, max_blank=1)
                used = "simple"
                break

        self.txt_out.config(state="normal")
        self.txt_out.delete("1.0", tk.END)
        self.txt_out.insert("1.0", result if result is not None else code)
        self.txt_out.config(state="normal")
        self._update_formatter_state(f"Formatted with: {used}")

        if used == "simple" and (black is None and autopep8 is None):
            self.after(
                50,
                lambda: messagebox.showinfo(
                    "Tip",
                    "Для более качественного форматирования установите:\n"
                    "pip install black autopep8",
                ),
            )


if __name__ == "__main__":
    app = BeautifyApp()
    app.mainloop()
