import csv
from collections import Counter
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tkinter as tk
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Optional
from tkinter import filedialog, messagebox, ttk

def _get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = _get_app_dir()
BASE_DIR = APP_DIR
DB_NAME = str(BASE_DIR / "envanter.db")
LOG_FILE = str(BASE_DIR / "envanter.log")
LOGO_FILENAME = "TUiK_logo_Tr.jpg"


def _user_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / "envanter_config.json"


def _central_config_path() -> Path:
    return APP_DIR / "envanter_config.json"


def _central_path_text_file() -> Path:
    return APP_DIR / "envanter_db_path.txt"


def _config_path() -> Path:
    return _user_config_path()


def _read_db_path_from_config(path: Path) -> Optional[str]:
    try:
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        saved = (data.get("db_path") or "").strip()
        return saved or None
    except (OSError, json.JSONDecodeError):
        return None


def _read_db_path_from_text(path: Path) -> Optional[str]:
    try:
        if not path.exists():
            return None
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip().strip('"')
            if line and not line.startswith("#"):
                return line
    except OSError:
        return None
    return None


def _configured_db_paths():
    paths = []
    central_text = _read_db_path_from_text(_central_path_text_file())
    if central_text:
        paths.append((_central_path_text_file(), Path(central_text)))

    central = _read_db_path_from_config(_central_config_path())
    if central:
        paths.append((_central_config_path(), Path(central)))

    user = _read_db_path_from_config(_user_config_path())
    if user:
        paths.append((_user_config_path(), Path(user)))

    return paths


def _load_saved_db() -> Optional[str]:
    configured = _configured_db_paths()
    if not configured:
        return None
    return str(configured[0][1])


def _save_db_path(db_path: str):
    path = _user_config_path()
    try:
        path.write_text(json.dumps({"db_path": db_path}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _set_db_path(db_path: Path, save: bool = True):
    global BASE_DIR, DB_NAME, LOG_FILE
    db_path = db_path.resolve()
    DB_NAME = str(db_path)
    BASE_DIR = db_path.parent
    LOG_FILE = str(BASE_DIR / "envanter.log")
    if save:
        _save_db_path(DB_NAME)


def _candidate_db_paths():
    candidates = []

    env_db = os.environ.get("ENVANTER_DB_PATH")
    if env_db:
        candidates.append(Path(env_db))

    env_data_dir = os.environ.get("ENVANTER_DATA_DIR")
    if env_data_dir:
        candidates.append(Path(env_data_dir) / "envanter.db")

    candidates.extend(path for _config_file, path in _configured_db_paths())

    candidates.extend(
        [
            APP_DIR / "EnvanterVeri" / "envanter.db",
            APP_DIR.parent / "EnvanterVeri" / "envanter.db",
            Path.cwd() / "EnvanterVeri" / "envanter.db",
            Path.home() / "Documents" / "EnvanterVeri" / "envanter.db",
        ]
    )

    candidates.append(APP_DIR / "envanter.db")

    seen = set()
    for candidate in candidates:
        normalized = str(candidate.expanduser().resolve())
        if normalized in seen:
            continue
        seen.add(normalized)
        yield Path(normalized)


def _select_existing_db() -> Optional[str]:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askopenfilename(
        title="Mevcut envanter veritabanını seçin",
        filetypes=[("Envanter DB", "*.db"), ("Tüm Dosyalar", "*.*")],
    )
    root.destroy()
    return path or None


def _resolve_db_paths():
    configured = _configured_db_paths()
    for config_file, db_path in configured:
        if db_path.exists():
            _set_db_path(db_path, save=False)
            return

    if configured:
        config_text = "\n".join(f"{config_file}: {db_path}" for config_file, db_path in configured)
        messagebox.showwarning(
            "Veritabani Yolu Bulunamadi",
            "Config dosyasinda veritabani yolu var ama dosya bulunamadi.\n\n"
            f"{config_text}\n\n"
            "Simdi dogru envanter.db dosyasini secin.",
        )
        chosen = _select_existing_db()
        if chosen:
            _set_db_path(Path(chosen))
            return

    for candidate in _candidate_db_paths():
        if candidate.exists():
            _set_db_path(candidate)
            return
    if Path(DB_NAME).exists():
        return
    chosen = _select_existing_db()
    if chosen:
        _set_db_path(Path(chosen))
SEARCH_DEBOUNCE_MS = 300
USER_SEARCH_PLACEHOLDER = "Kullanıcı adı, ad soyad, birim, rol vb. ile arama yapın (ş, ğ, ü, ö, ç desteklenir)..."
USER_SEARCH_FIELDS = ("username", "kullanici_ad", "role", "gorev", "birim", "telefon", "eposta", "adres", "tckn")
USER_SEARCH_MIN_CHARS = 2
ASSET_SEARCH_FIELDS = (
    "sicil_no", "tur", "marka", "model", "seri_no", "durum",
    "gelis_tarih", "islemci", "bellek", "hdd_kapasite", "ssd_kapasite",
    "olcu_birimi", "fiyat", "saglama_sekli", "pc_adi", "birim", "kullanici", "tckn", "notlar",
)
ASSET_SEARCH_MIN_CHARS = 2
STATUS_VALUES = ["AKTİF", "PASİF", "ARIZALI", "DEPO", "SERVİSTE", "HURDA", "DEVİR"]
BILGISAYAR_TURU_VALUES = ["MASAÜSTÜ", "DİZÜSTÜ", "TABLET", "MONİTOR", "KULAKLIK"]
ROLE_VALUES = ["admin", "personel", "kurum-dışı"]
BIRIM_VALUES = [
    "",
    "BİLGİ İŞLEM VE İLETİŞİM TAKIMI",
    "DENİZLİ BÖLGE MÜDÜRLÜĞÜ",
    "HANEHALKI BÜTÇE İSTATİSTİKLERİ TAKIMI",
    "İDARİ VE MALİ İŞLER GRUP MÜDÜRLÜĞÜ",
    "KISA DÖNEMLİ SOSYAL ARAŞTIRMALAR TAKIMI",
    "HANEHALKI İŞGÜCÜ İSTATİSTİKLERİ TAKIMI",
    "YILLIK SOSYAL ARAŞTIRMALAR TAKIMI",
    "FİYAT İSTATİSTİKLERİ TAKIMI",
    "KISA DÖNEMLİ İŞ İSTATİSTİKLERİ TAKIMI",
    "TARIM VE ÇEVRE İSTATİSTİKLERİ TAKIMI",
    "YILLIK İŞ İSTATİSTİKLERİ TAKIMI",
    "EKONOMİK ARAŞTIRMALAR GRUP MÜDÜRLÜĞÜ",
    "SOSYAL ARAŞTIRMALAR GRUP MÜDÜRLÜĞÜ",
]
ALL_DEPARTMENTS = "Tüm Birimler"
NO_DEPARTMENT = "BİRİM YOK"
ALL_STATUSES = "Tüm Liste"
ALL_TYPES = "Tüm Türler"
ALL_BRANDS = "Tüm Markalar"
ALL_MODELS = "Tüm Modeller"
REQUIRED_FIELDS = ["sicil_no", "tur", "marka", "model", "seri_no", "durum"]
DATA_FIELDS = [
    "sicil_no",
    "tur",
    "marka",
    "model",
    "seri_no",
    "durum",
    "gelis_tarih",
    "islemci",
    "bellek",
    "hdd_kapasite",
    "ssd_kapasite",
    "olcu_birimi",
    "fiyat",
    "saglama_sekli",
    "pc_adi",
    "birim",
    "kullanici",
    "tckn",
    "notlar",
]
TURKISH_ALPHABET = "a b c ç d e f g ğ h ı i j k l m n o ö p r s ş t u ü v y z".split()


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password: str):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def write_log(user: str, action: str, status: str = "OK", detail: str = ""):
    log_user = (user or "-").strip() or "-"
    log_action = (action or "-").strip() or "-"
    log_status = (status or "OK").strip() or "OK"
    clean_detail = (detail or "").replace("\n", " ").replace("\r", " ").strip()
    line = f"{now_iso()} | user={log_user} | action={log_action} | status={log_status}"
    if clean_detail:
        line += f" | detail={clean_detail}"
    line += "\n"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def _open_db():
    conn = sqlite3.connect(DB_NAME)
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.Error:
        pass
    return conn


def ensure_auth_db():
    with _open_db() as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'personel', 'kurum-dışı')),
                tckn TEXT,
                kullanici_ad TEXT,
                gorev TEXT,
                birim TEXT,
                telefon TEXT,
                eposta TEXT,
                dogum_tarihi TEXT,
                adres TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        user_cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        extra_user_cols = [
            "tckn",
            "kullanici_ad",
            "gorev",
            "birim",
            "telefon",
            "eposta",
            "dogum_tarihi",
            "adres",
        ]
        for col in extra_user_cols:
            if col not in user_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")

        # Rol kısıtını "kurum-dışı" için güncelle.
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
        ).fetchone()
        if row and row["sql"]:
            sql = row["sql"].lower().replace(" ", "")
            expected = "rolein('admin','personel','kurum-dışı')"
            if expected not in sql:
                existing_cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
                new_cols = [
                    "id",
                    "username",
                    "password_hash",
                    "role",
                    "tckn",
                    "kullanici_ad",
                    "gorev",
                    "birim",
                    "telefon",
                    "eposta",
                    "dogum_tarihi",
                    "adres",
                    "created_at",
                ]
                cols_to_copy = [c for c in new_cols if c in existing_cols]
                col_list = ", ".join(cols_to_copy)
                conn.execute("ALTER TABLE users RENAME TO users_old")
                conn.execute(
                    """
                    CREATE TABLE users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('admin', 'personel', 'kurum-dışı')),
                        tckn TEXT,
                        kullanici_ad TEXT,
                        gorev TEXT,
                        birim TEXT,
                        telefon TEXT,
                        eposta TEXT,
                        dogum_tarihi TEXT,
                        adres TEXT,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                if cols_to_copy:
                    conn.execute(
                        f"INSERT INTO users ({col_list}) SELECT {col_list} FROM users_old"
                    )
                conn.execute("DROP TABLE users_old")

        row = conn.execute("SELECT COUNT(*) AS total FROM users").fetchone()
        if row and row["total"] == 0:
            conn.execute(
                """
                INSERT INTO users (username, password_hash, role, created_at)
                VALUES (?, ?, ?, ?)
                """,
                ("admin", hash_password("admin123"), "admin", now_iso()),
            )

        # Eski kayıtlarda şifre boş gelebiliyor. Geçiş için boş şifreleri TCKN ile doldur.
        empty_pw_rows = conn.execute(
            """
            SELECT id, username, tckn
            FROM users
            WHERE password_hash IS NULL OR TRIM(password_hash) = ''
            """
        ).fetchall()
        for user_row in empty_pw_rows:
            raw_tckn = (user_row["tckn"] or "").strip()
            init_password = raw_tckn if raw_tckn else (user_row["username"] or "").strip()
            if not init_password:
                init_password = "123456"
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (hash_password(init_password), user_row["id"]),
            )
        conn.commit()


class LoginDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk):
        super().__init__(parent)
        self.result = None
        self._setup_dialog_style()

        self.title("Yönetici Girişi")
        self.resizable(False, False)
        self.grab_set()

        outer = ttk.Frame(self, style="Login.Bg.TFrame", padding=12)
        outer.pack(fill="both", expand=True)

        frame = ttk.Frame(outer, style="Login.Card.TFrame", padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Hoş Geldiniz", style="Login.Title.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 2)
        )
        ttk.Label(
            frame,
            text="Lütfen hesap bilgilerinizle giriş yapın",
            style="Login.Muted.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))

        ttk.Label(frame, text="TCKN").grid(row=2, column=0, sticky="w", pady=(0, 6))
        self.username_entry = ttk.Entry(frame, width=30)
        self.username_entry.grid(row=2, column=1, pady=(0, 6), sticky="ew")

        ttk.Label(frame, text="Şifre").grid(row=3, column=0, sticky="w", pady=(0, 10))
        self.password_entry = ttk.Entry(frame, width=30, show="*")
        self.password_entry.grid(row=3, column=1, pady=(0, 10), sticky="ew")

        info = ttk.Label(
            frame,
            text="Hesap bilgileriniz için sistem yöneticinizle iletişime geçin.",
            style="Login.Muted.TLabel",
        )
        info.grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 12))

        button_frame = ttk.Frame(frame, style="Login.Card.TFrame")
        button_frame.grid(row=5, column=0, columnspan=2, sticky="e")
        ttk.Button(button_frame, text="İptal", command=self.on_cancel, style="Login.Soft.TButton").pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(button_frame, text="Giriş", command=self.on_login, style="Login.Primary.TButton").pack(side="right")

        frame.columnconfigure(1, weight=1)

        self.username_entry.focus_set()
        self.bind("<Return>", lambda _evt: self.on_login())
        self.protocol("WM_DELETE_WINDOW", self.on_cancel)

        self.update_idletasks()
        w = self.winfo_reqwidth()
        h = self.winfo_reqheight()
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.deiconify()
        self.lift()
        self.focus_force()

    def _setup_dialog_style(self):
        self.configure(bg="#f6fbf3")
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("Login.Bg.TFrame", background="#f3f6fb")
        style.configure("Login.Card.TFrame", background="#ffffff")
        style.configure(
            "Login.Title.TLabel",
            background="#ffffff",
            foreground="#0f766e",
            font=("Segoe UI Semibold", 13),
        )
        style.configure(
            "Login.Muted.TLabel",
            background="#ffffff",
            foreground="#6b7280",
        )
        style.configure(
            "Login.Primary.TButton",
            background="#0f766e",
            foreground="white",
            padding=(12, 6),
            borderwidth=0,
        )
        style.map("Login.Primary.TButton", background=[("active", "#115e59")])

        style.configure(
            "Login.Soft.TButton",
            background="#e5e7eb",
            foreground="#111827",
            padding=(12, 6),
            borderwidth=0,
        )
        style.map("Login.Soft.TButton", background=[("active", "#d1d5db")])

    def on_login(self):
        login_id = self.username_entry.get().strip()
        login_tckn = "".join(ch for ch in login_id if ch.isdigit())
        password = self.password_entry.get().strip()
        if not login_id or not password:
            write_log(login_id or "-", "LOGIN", "FAIL", "missing tckn/username or password")
            messagebox.showwarning("Uyarı", "TCKN ve şifre zorunludur.", parent=self)
            return

        with _open_db() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT username, password_hash, role
                FROM users
                WHERE TRIM(tckn) = ?
                   OR LOWER(TRIM(username)) = LOWER(TRIM(?))
                LIMIT 1
                """,
                (login_tckn or login_id, login_id),
            ).fetchone()

        if not row or row["password_hash"] != hash_password(password):
            write_log(login_id, "LOGIN", "FAIL", "invalid credentials")
            messagebox.showerror("Hata", "TCKN veya şifre hatalı.", parent=self)
            return

        if row["role"] == "kurum-dışı":
            write_log(row["username"], "LOGIN", "FAIL", "role=kurum-dışı")
            messagebox.showerror("Yetki", "Bu hesap pasiftir. Islem yapilamaz.", parent=self)
            return

        self.result = {"username": row["username"], "role": row["role"]}
        write_log(row["username"], "LOGIN", "OK", f"role={row['role']}")
        self.destroy()

    def on_cancel(self):
        self.result = None
        self.destroy()


class UserManagementDialog(tk.Toplevel):
    def __init__(self, parent, conn, current_username):
        super().__init__(parent)
        
        # Veritabanını hazırla
        ensure_auth_db()
        
        self.conn = conn
        self.current_username = current_username
        self.selected_user_id = None
        self.selected_username = ""
        self.selected_role = ""
        self.show_new_password = tk.BooleanVar(value=False)
        self.show_reset_password = tk.BooleanVar(value=False)
        self.search_var = tk.StringVar()
        self.search_after_id = None
        self.user_search_cache = []
        self.user_sort_column = "username"
        self.user_sort_desc = False
        self.user_heading_texts = {
            "id": "ID",
            "tckn": "TCKN",
            "username": "Kullanıcı Adı",
            "role": "Rol",
            "gorev": "Görev",
            "birim": "Birim",
            "telefon": "Telefon",
            "eposta": "E-posta",
            "dogum_tarihi": "Doğum Tarihi",
            "adres": "Adres",
            "created_at": "Oluşturma",
        }
        self.stats_total_var = tk.StringVar(value="Toplam: 0")
        self.stats_gorev_var = tk.StringVar(value="Görev: -")
        self.stats_visible_var = tk.StringVar(value="Listede: 0")

        self.title("Kullanıcı Yönetimi")
        self.geometry("1320x960")
        self.minsize(1100, 560)
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        self._load_users(refresh_cache=True)
        self.protocol("WM_DELETE_WINDOW", self.secure_close)

    def _build_ui(self):
        self.root_frame = ttk.Frame(self, padding=10, style="Card.TFrame")
        self.root_frame.pack(fill="both", expand=True)

        self._build_user_header()
        self._build_user_search()
        self._build_user_stats()
        self._build_user_table()
        self._build_user_form()
        self._build_user_security()
        self._build_user_footer()

    def _build_user_header(self):
        ttk.Label(self.root_frame, text="Kullanıcılar", style="Title.TLabel").pack(anchor="w", pady=(0, 8))

    def _build_user_search(self):
        search_frame = ttk.Frame(self.root_frame, style="Card.TFrame", padding=(12, 8))
        search_frame.pack(fill="x", pady=(0, 8))

        ttk.Label(search_frame, text="Kullanıcı Ara", style="Title.TLabel").pack(side="left", padx=(0, 8))

        self.search_entry = ttk.Entry(
            search_frame,
            textvariable=self.search_var,
            width=50,
            font=("Segoe UI", 10),
        )
        self.search_entry.insert(0, USER_SEARCH_PLACEHOLDER)
        self.search_entry.config(foreground="gray")
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.search_entry.bind("<KeyRelease>", self._on_search_change)

        self.clear_button = ttk.Button(
            search_frame,
            text="Temizle",
            command=self._clear_search,
            style="Soft.TButton",
            width=10,
        )
        self.clear_button.pack(side="right")

        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)

        self._update_clear_button_visibility()

    def _build_user_stats(self):
        stats_frame = ttk.Frame(self.root_frame, style="Card.TFrame")
        stats_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(stats_frame, textvariable=self.stats_total_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(stats_frame, textvariable=self.stats_visible_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(stats_frame, textvariable=self.stats_gorev_var, style="Count.TLabel").pack(side="left", padx=(0, 8))

    def _build_user_table(self):
        table_frame = ttk.Frame(self.root_frame, style="Card.TFrame")
        table_frame.pack(fill="both", expand=True)

        self.user_columns = (
            "id",
            "tckn",
            "username",
            "role",
            "gorev",
            "birim",
            "telefon",
            "eposta",
            "dogum_tarihi",
            "adres",
            "created_at",
        )
        self.user_tree = ttk.Treeview(table_frame, columns=self.user_columns, show="headings", height=10)
        for col in self.user_columns:
            self.user_tree.heading(
                col,
                text=self.user_heading_texts[col],
                command=lambda c=col: self._on_user_heading_click(c),
            )

        self.user_tree.column("id", width=60, anchor="center")
        self.user_tree.column("tckn", width=130, anchor="center")
        self.user_tree.column("username", width=160, anchor="center")
        self.user_tree.column("role", width=120, anchor="center")
        self.user_tree.column("gorev", width=140, anchor="center")
        self.user_tree.column("birim", width=140, anchor="center")
        self.user_tree.column("telefon", width=130, anchor="center")
        self.user_tree.column("eposta", width=180, anchor="center")
        self.user_tree.column("dogum_tarihi", width=120, anchor="center")
        self.user_tree.column("adres", width=220, anchor="center")
        self.user_tree.column("created_at", width=220, anchor="center")

        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.user_tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.user_tree.xview)
        self.user_tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.user_tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        self.user_tree.bind("<<TreeviewSelect>>", self._on_user_select)
        self._style_user_tree_tags()
        self._refresh_user_heading_labels()

    def _build_user_form(self):
        add_frame = ttk.LabelFrame(self.root_frame, text="Kullanıcı Formu", padding=10, style="Card.TLabelframe")
        add_frame.pack(fill="x", pady=(10, 6))

        label_pad = (0, 6)
        field_pad = (0, 14)
        row_pad = 4

        ttk.Label(add_frame, text="Kullanıcı Adı").grid(
            row=0, column=0, sticky="w", padx=label_pad, pady=row_pad
        )
        self.new_username_entry = ttk.Entry(add_frame, width=30)
        self.new_username_entry.grid(row=0, column=1, sticky="ew", padx=field_pad, pady=row_pad)

        ttk.Label(add_frame, text="Şifre").grid(row=0, column=2, sticky="w", padx=label_pad, pady=row_pad)
        self.new_password_entry = ttk.Entry(add_frame, width=30, show="*")
        self.new_password_entry.grid(row=0, column=3, sticky="ew", padx=field_pad, pady=row_pad)
        ttk.Checkbutton(
            add_frame,
            text="Göster",
            variable=self.show_new_password,
            command=self._toggle_new_password_visibility,
        ).grid(row=0, column=4, sticky="w", padx=(0, 8), pady=row_pad)

        ttk.Label(add_frame, text="Rol").grid(row=1, column=0, sticky="w", padx=label_pad, pady=row_pad)
        self.new_role_combo = ttk.Combobox(add_frame, state="readonly", values=ROLE_VALUES, width=14)
        self.new_role_combo.grid(row=1, column=1, sticky="w", padx=field_pad, pady=row_pad)
        self.new_role_combo.set("personel")

        ttk.Label(add_frame, text="Telefon").grid(row=1, column=2, sticky="w", padx=label_pad, pady=row_pad)
        self.new_telefon_entry = ttk.Entry(add_frame, width=30)
        self.new_telefon_entry.grid(row=1, column=3, sticky="ew", padx=field_pad, pady=row_pad)

        ttk.Label(add_frame, text="TCKN").grid(row=2, column=0, sticky="w", padx=label_pad, pady=row_pad)
        self.new_tckn_entry = ttk.Entry(add_frame, width=30)
        self.new_tckn_entry.grid(row=2, column=1, sticky="ew", padx=field_pad, pady=row_pad)

        ttk.Label(add_frame, text="E-posta").grid(row=2, column=2, sticky="w", padx=label_pad, pady=row_pad)
        self.new_eposta_entry = ttk.Entry(add_frame, width=30)
        self.new_eposta_entry.grid(row=2, column=3, sticky="ew", padx=field_pad, pady=row_pad)

        ttk.Label(add_frame, text="Görev").grid(row=3, column=0, sticky="w", padx=label_pad, pady=row_pad)
        self.new_gorev_entry = ttk.Entry(add_frame, width=30)
        self.new_gorev_entry.grid(row=3, column=1, sticky="ew", padx=field_pad, pady=row_pad)

        ttk.Label(add_frame, text="Doğum Tarihi").grid(row=3, column=2, sticky="w", padx=label_pad, pady=row_pad)
        self.new_dogum_tarihi_entry = ttk.Entry(add_frame, width=30)
        self.new_dogum_tarihi_entry.grid(row=3, column=3, sticky="ew", padx=field_pad, pady=row_pad)

        ttk.Label(add_frame, text="Birim").grid(row=4, column=0, sticky="w", padx=label_pad, pady=row_pad)
        self.new_birim_combo = ttk.Combobox(add_frame, state="readonly", values=BIRIM_VALUES, width=30)
        self.new_birim_combo.set("")
        self.new_birim_combo.grid(row=4, column=1, sticky="ew", padx=field_pad, pady=row_pad)

        ttk.Label(add_frame, text="Adres").grid(row=4, column=2, sticky="w", padx=label_pad, pady=row_pad)
        self.new_adres_entry = ttk.Entry(add_frame, width=30)
        self.new_adres_entry.grid(row=4, column=3, sticky="ew", padx=field_pad, pady=row_pad)

        button_row = ttk.Frame(add_frame, style="Card.TFrame")
        button_row.grid(row=6, column=0, columnspan=6, sticky="w", pady=(8, 2))
        ttk.Button(button_row, text="Kullanıcı Ekle", command=self._add_user, style="Primary.TButton").pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(button_row, text="Seçiliyi Güncelle", command=self._update_user_all_fields, style="Soft.TButton").pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(button_row, text="Kullanıcı Sil", command=self._delete_user, style="Danger.TButton").pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(
            button_row, text="Excel Dışa Aktar", command=self._export_users_excel, style="Export.TButton"
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            button_row, text="Excel İçe Aktar", command=self._import_users_excel, style="Import.TButton"
        ).pack(side="left", padx=(0, 8))
        ttk.Button(button_row, text="ÇIKIŞ", command=self.secure_close, style="Danger.TButton").pack(
            side="left"
        )

        add_frame.columnconfigure(1, weight=1)
        add_frame.columnconfigure(3, weight=1)

    def _build_user_security(self):
        security_frame = ttk.LabelFrame(self.root_frame, text="Guvenlik", padding=12, style="Security.TLabelframe")
        security_frame.pack(fill="x", pady=(0, 6))

        label_pad = (0, 6)
        field_pad = (0, 14)
        row_pad = 4

        ttk.Label(security_frame, text="Yeni Şifre").grid(row=0, column=0, sticky="w", padx=label_pad, pady=row_pad)
        self.reset_password_entry = ttk.Entry(security_frame, width=30, show="*")
        self.reset_password_entry.grid(row=0, column=1, sticky="ew", padx=field_pad, pady=row_pad)
        ttk.Checkbutton(
            security_frame,
            text="Göster",
            variable=self.show_reset_password,
            command=self._toggle_reset_password_visibility,
        ).grid(row=0, column=2, sticky="w", padx=(0, 8), pady=row_pad)

        ttk.Button(
            security_frame, text="Şifre Sıfırla", command=self._reset_password, style="Soft.TButton"
        ).grid(row=0, column=3, sticky="w", padx=(0, 18), pady=row_pad)

        security_frame.columnconfigure(1, weight=1)

    def _build_user_footer(self):
        self.info_var = tk.StringVar(value="Seçili kullanıcı: -")
        ttk.Label(self.root_frame, textvariable=self.info_var, style="Muted.TLabel").pack(anchor="w", pady=(4, 0))

    def _style_user_tree_tags(self):
        self.user_tree.tag_configure("even", background="#ffffff")
        self.user_tree.tag_configure("odd", background="#f7fafc")

    def _refresh_user_heading_labels(self):
        for col in self.user_columns:
            base = self.user_heading_texts[col]
            if col == self.user_sort_column:
                arrow = " v" if self.user_sort_desc else " ^"
                self.user_tree.heading(col, text=f"{base}{arrow}")
            else:
                self.user_tree.heading(col, text=base)

    def _is_admin_user(self):
        row = self.conn.execute(
            "SELECT role FROM users WHERE username = ?",
            (self.current_username,),
        ).fetchone()
        return bool(row and row["role"] == "admin")

    def _normalize_user_header_key(self, key):
        s = "" if key is None else str(key).strip().replace("\ufeff", "")
        s = s.lower()
        tr_map = str.maketrans({
            "ı": "i", "İ": "i",
            "ş": "s", "Ş": "s",
            "ğ": "g", "Ğ": "g",
            "ü": "u", "Ü": "u",
            "ö": "o", "Ö": "o",
            "ç": "c", "Ç": "c",
        })
        s = s.translate(tr_map)
        s = unicodedata.normalize("NFKD", s)
        s = "".join(ch for ch in s if not unicodedata.combining(ch))
        s = s.replace("_", " ").replace("-", " ")
        s = " ".join(s.split())
        return s

    def _export_users_excel(self):
        try:
            if not self._is_admin_user():
                messagebox.showerror("Yetki", "Excel dışa aktarma sadece admin kullanıcıya açıktır.")
                return
            rows = self.conn.execute(
                """
                SELECT id, tckn, username, role, gorev, birim, telefon, eposta, dogum_tarihi, adres, created_at
                FROM users
                ORDER BY username COLLATE NOCASE ASC
                """
            ).fetchall()
            if not rows:
                messagebox.showwarning("Uyarı", "Dışa aktarılacak kullanıcı yok.")
                return

            path = filedialog.asksaveasfilename(
                title="Kullanıcıları Excel'e Kaydet",
                defaultextension=".xlsx",
                filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
            )
            if not path:
                messagebox.showwarning("Uyarı", "Kaydetme iptal edildi.")
                return

            try:
                from openpyxl import Workbook
                from openpyxl.styles import Font, Alignment, PatternFill
            except ImportError:
                messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
                return

            wb = Workbook()
            ws = wb.active
            ws.title = "Kullanıcılar"

            headers = [
                "id",
                "tckn",
                "username",
                "role",
                "gorev",
                "birim",
                "telefon",
                "eposta",
                "dogum_tarihi",
                "adres",
                "created_at",
            ]
            ws.append(headers)
            header_fill = PatternFill("solid", fgColor="E2E8F0")
            for col_idx, _h in enumerate(headers, start=1):
                cell = ws.cell(row=1, column=col_idx)
                cell.font = Font(bold=True)
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for r in rows:
                ws.append([r[h] if r[h] is not None else "" for h in headers])

            for col_cells in ws.columns:
                length = max(len(str(cell.value or "")) for cell in col_cells)
                ws.column_dimensions[col_cells[0].column_letter].width = min(45, max(10, length + 2))
            try:
                wb.save(path)
            except OSError:
                messagebox.showerror("Hata", "Dosya kaydedilemedi. Dosya açik olabilir.")
                return
            if not Path(path).exists():
                messagebox.showerror("Hata", "Dosya kaydedilemedi. Yetki veya yol problemi olabilir.")
                return

            write_log(self.current_username, "EXPORT_USERS_XLSX", "OK", f"path={path}; rows={len(rows)}")
            messagebox.showinfo("Bilgi", f"Kullanıcılar Excel olarak kaydedildi:\n{path}")
        except Exception as exc:
            write_log(self.current_username, "EXPORT_USERS_XLSX", "FAIL", f"error={exc}")
            messagebox.showerror("Hata", f"Excel dışa aktarma başarısız:\n{exc}")

    def _read_user_xlsx_rows(self, path):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise RuntimeError("Excel için openpyxl gerekli. Kurulum: pip install openpyxl")

        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb.active
            it = ws.iter_rows(values_only=True)
            headers = next(it, None)
            if not headers:
                return []
            headers = [str(h).strip() if h is not None else "" for h in headers]
            rows = []
            for row in it:
                raw = {headers[i]: row[i] for i in range(min(len(headers), len(row)))}
                rows.append(raw)
            return rows
        finally:
            wb.close()

    def _import_users_excel(self):
        if not self._is_admin_user():
            messagebox.showerror("Yetki", "Excel ice aktarma sadece admin kullanıcıya açıktır.")
            return

        path = filedialog.askopenfilename(
            title="Kullanıcıları Excel'den Al",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            return

        try:
            raw_rows = self._read_user_xlsx_rows(path)
        except RuntimeError as exc:
            messagebox.showerror("Hata", str(exc))
            return

        if not raw_rows:
            messagebox.showwarning("Uyarı", "İçe aktarılacak satır bulunamadı.")
            return

        key_map = {
            "id": "id",
            "tckn": "tckn",
            "tc kimlik": "tckn",
            "username": "username",
            "kullanici adi": "username",
            "rol": "role",
            "role": "role",
            "gorev": "gorev",
            "birim": "birim",
            "telefon": "telefon",
            "eposta": "eposta",
            "email": "eposta",
            "dogum tarihi": "dogum_tarihi",
            "adres": "adres",
            "sifre": "password",
            "password": "password",
        }

        inserted = 0
        updated = 0
        invalid = 0
        failures = []

        for raw in raw_rows:
            data = {}
            for k, v in raw.items():
                norm_k = self._normalize_user_header_key(k)
                target = key_map.get(norm_k)
                if target:
                    data[target] = "" if v is None else str(v).strip()

            username = (data.get("username") or "").strip()
            role = (data.get("role") or "").strip()
            tckn = (data.get("tckn") or "").strip()

            if not username or role not in ROLE_VALUES:
                invalid += 1
                failures.append({**data, "hata": "username/role eksik veya hatalı"})
                continue
            if tckn and (len(tckn) != 11 or not tckn.isdigit()):
                invalid += 1
                failures.append({**data, "hata": "TCKN 11 haneli sayı olmalı"})
                continue

            row = self.conn.execute(
                "SELECT id, password_hash FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            try:
                if row:
                    update_vals = (
                        role,
                        tckn or None,
                        data.get("gorev") or None,
                        data.get("birim") or None,
                        data.get("telefon") or None,
                        data.get("eposta") or None,
                        data.get("dogum_tarihi") or None,
                        data.get("adres") or None,
                        username,
                    )
                    self.conn.execute(
                        """
                        UPDATE users
                        SET role = ?,
                            tckn = ?,
                            gorev = ?,
                            birim = ?,
                            telefon = ?,
                            eposta = ?,
                            dogum_tarihi = ?,
                            adres = ?
                        WHERE username = ?
                        """,
                        update_vals,
                    )
                    if data.get("password"):
                        self.conn.execute(
                            "UPDATE users SET password_hash = ? WHERE username = ?",
                            (hash_password(data["password"]), username),
                        )
                    updated += 1
                else:
                    raw_pw = data.get("password") or tckn or username or "123456"
                    self.conn.execute(
                        """
                        INSERT INTO users
                            (username, password_hash, role, tckn, kullanici_ad, gorev, birim, telefon, eposta, dogum_tarihi, adres, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            username,
                            hash_password(raw_pw),
                            role,
                            tckn or None,
                            username,
                            data.get("gorev") or None,
                            data.get("birim") or None,
                            data.get("telefon") or None,
                            data.get("eposta") or None,
                            data.get("dogum_tarihi") or None,
                            data.get("adres") or None,
                            now_iso(),
                        ),
                    )
                    inserted += 1
            except sqlite3.IntegrityError:
                invalid += 1
                failures.append({**data, "hata": "Veri çakışmasi"})
                continue

        self.conn.commit()
        self._load_users(refresh_cache=True)
        write_log(
            self.current_username,
            "IMPORT_USERS_XLSX",
            "OK",
            f"inserted={inserted}; updated={updated}; invalid={invalid}",
        )

        messagebox.showinfo(
            "Bilgi",
            f"İçe aktarma tamamlandi.\nEklenen: {inserted}\nGüncellenen: {updated}\nGeçersiz: {invalid}",
        )

    def _on_user_heading_click(self, column):
        if self.user_sort_column == column:
            self.user_sort_desc = not self.user_sort_desc
        else:
            self.user_sort_column = column
            self.user_sort_desc = False
        self._refresh_user_heading_labels()
        self._load_users()

    def _sorted_user_rows(self, rows):
        column = self.user_sort_column

        if column == "id":
            return sorted(rows, key=lambda r: int(r["id"] or 0), reverse=self.user_sort_desc)

        if column in ("created_at", "dogum_tarihi"):
            return sorted(rows, key=lambda r: (r[column] or ""), reverse=self.user_sort_desc)

        def sort_key(row):
            text = self._normalize_person_text(row[column] or "")
            return (1 if not text else 0, text)

        return sorted(rows, key=sort_key, reverse=self.user_sort_desc)

    def _on_search_change(self, _event=None):
        current_text = self.search_var.get().strip()
        if current_text and current_text != USER_SEARCH_PLACEHOLDER:
            self.search_entry.config(foreground="black")
            if self.search_after_id:
                self.after_cancel(self.search_after_id)
            self.search_after_id = self.after(SEARCH_DEBOUNCE_MS, self._load_users)
        else:
            if self.search_after_id:
                self.after_cancel(self.search_after_id)
                self.search_after_id = None
            self._load_users()
        self._update_clear_button_visibility()

    def _clear_search(self):
        self.search_var.set("")
        self._load_users()
        self._update_clear_button_visibility()
        # Reset to placeholder
        self.search_entry.delete(0, tk.END)
        self.search_entry.insert(0, USER_SEARCH_PLACEHOLDER)
        self.search_entry.config(foreground="gray", font=("Segoe UI", 10))

    def _update_clear_button_visibility(self):
        current_text = self.search_var.get().strip()
        has_text = bool(current_text and current_text != USER_SEARCH_PLACEHOLDER)
        if has_text:
            self.clear_button.config(text="✕ Temizle")
        else:
            self.clear_button.config(text="Temizle")

    def _on_search_focus_in(self, _event=None):
        # Remove placeholder text when focused
        if self.search_entry.get() == USER_SEARCH_PLACEHOLDER:
            self.search_entry.delete(0, tk.END)
            self.search_entry.config(foreground="black", font=("Segoe UI", 10, "bold"))

    def _on_search_focus_out(self, _event=None):
        # Add placeholder text back if empty
        if not self.search_var.get().strip():
            self.search_entry.insert(0, USER_SEARCH_PLACEHOLDER)
            self.search_entry.config(foreground="gray", font=("Segoe UI", 10))
        else:
            self.search_entry.config(font=("Segoe UI", 10))

    def _normalize_person_text(self, text: str):
        """Türkçe karakterleri normalize eder ve arama için hazırlar"""
        if not text or not text.strip():
            return ""
        
        s = text.strip()
        
        # Türkçe karakterleri İngilizce karşılıklarına çevir
        tr_map = str.maketrans({
            "ı": "i", "İ": "i", "I": "i",
            "ş": "s", "Ş": "s",
            "ğ": "g", "Ğ": "g",
            "ü": "u", "Ü": "u",
            "ö": "o", "Ö": "o",
            "ç": "c", "Ç": "c",
            "â": "a", "Â": "a",
            "î": "i", "Î": "i",
            "û": "u", "Û": "u",
            "ô": "o", "Ô": "o",
        })
        s = s.translate(tr_map)
        
        # Unicode normalizasyonu
        s = unicodedata.normalize("NFKD", s)
        s = "".join(ch for ch in s if not unicodedata.combining(ch))
        
        # Fazla boşlukları temizle
        s = " ".join(s.split())
        
        return s.casefold()

    def _refresh_user_search_cache(self):
        rows = self.conn.execute(
            """
            SELECT id, tckn, kullanici_ad, username, role, gorev, birim, telefon, eposta, dogum_tarihi, adres, created_at
            FROM users
            ORDER BY username COLLATE NOCASE ASC
            """
        ).fetchall()

        cache = []
        for row in rows:
            search_text = " ".join((row[field] or "") for field in USER_SEARCH_FIELDS)
            cache.append(
                {
                    "row": row,
                    "raw_blob": search_text.casefold(),
                    "normalized_blob": self._normalize_person_text(search_text),
                }
            )

        self.user_search_cache = cache

    def _load_users(self, refresh_cache=False):
        for item in self.user_tree.get_children():
            self.user_tree.delete(item)

        if refresh_cache or not self.user_search_cache:
            self._refresh_user_search_cache()

        search_query = self.search_var.get().strip()
        if search_query == USER_SEARCH_PLACEHOLDER:
            search_query = ""

        if search_query and len(search_query) >= USER_SEARCH_MIN_CHARS:
            raw_query = search_query.casefold()
            normalized_query = self._normalize_person_text(search_query)
            use_normalized = bool(normalized_query and normalized_query != raw_query)

            rows = []
            for item in self.user_search_cache:
                if raw_query in item["raw_blob"]:
                    rows.append(item["row"])
                    continue
                if use_normalized and normalized_query in item["normalized_blob"]:
                    rows.append(item["row"])
        else:
            rows = [item["row"] for item in self.user_search_cache]

        rows = self._sorted_user_rows(rows)

        for idx, row in enumerate(rows):
            zebra = "even" if idx % 2 == 0 else "odd"
            self.user_tree.insert(
                "",
                "end",
                values=(
                    row["id"],
                    row["tckn"] or "",
                    row["username"] or "",
                    row["role"],
                    row["gorev"] or "",
                    row["birim"] or "",
                    row["telefon"] or "",
                    row["eposta"] or "",
                    row["dogum_tarihi"] or "",
                    row["adres"] or "",
                    row["created_at"],
                ),
                tags=(zebra,),
            )
        self._refresh_user_stats(visible_count=len(rows), visible_rows=rows)

        if search_query and len(search_query) < USER_SEARCH_MIN_CHARS:
            self.info_var.set(
                f"Seçili kullanıcı: {self.selected_username or '-'} | Toplam: {len(rows)} | En az {USER_SEARCH_MIN_CHARS} karakterle arama yapin"
            )
        else:
            self.info_var.set(
                f"Seçili kullanıcı: {self.selected_username or '-'} | Toplam: {len(rows)} | Arama: '{search_query}'"
                if search_query
                else f"Seçili kullanıcı: {self.selected_username or '-'} | Toplam: {len(rows)}"
            )

    def _refresh_user_stats(self, visible_count=0, visible_rows=None):
        row = self.conn.execute(
            """
            SELECT
                COUNT(*) AS total
            FROM users
            """
        ).fetchone()
        total = int(row["total"]) if row and row["total"] is not None else 0
        self.stats_total_var.set(f"Toplam: {total}")

        gorev_counts = {}
        if visible_rows is None:
            visible_rows = []
        for r in visible_rows:
            gorev = (r["gorev"] or "").strip()
            if not gorev:
                continue
            gorev_counts[gorev] = gorev_counts.get(gorev, 0) + 1

        if not gorev_counts:
            self.stats_gorev_var.set("Gorev: -")
        else:
            items = sorted(gorev_counts.items(), key=lambda kv: (-kv[1], kv[0].casefold()))
            parts = []
            max_items = 7
            for idx, (gorev_adi, toplam) in enumerate(items):
                if idx >= max_items:
                    break
                parts.append(f"{gorev_adi}={int(toplam)}")
            extra = len(items) - len(parts)
            if extra > 0:
                parts.append(f"+{extra} diger")
            self.stats_gorev_var.set("Görev: " + ", ".join(parts))
        self.stats_visible_var.set(f"Arama Sonucu: {visible_count}")

    def _on_user_select(self, _event):
        selected = self.user_tree.selection()
        if not selected:
            return

        values = self.user_tree.item(selected[0], "values")
        self.selected_user_id = int(values[0])
        self.selected_role = str(values[3])
        row = self.conn.execute(
            """
            SELECT username, role, tckn, kullanici_ad, gorev, birim, telefon, eposta, dogum_tarihi, adres
            FROM users
            WHERE id = ?
            """,
            (self.selected_user_id,),
        ).fetchone()
        self.selected_username = row["username"] if row else ""
        if row:
            self._fill_user_form(row)
        self.info_var.set(f"Seçili kullanıcı: {self.selected_username} ({self.selected_role})")

    def _fill_user_form(self, row):
        self.new_username_entry.delete(0, tk.END)
        self.new_username_entry.insert(0, row["username"] or "")
        self.new_tckn_entry.delete(0, tk.END)
        self.new_tckn_entry.insert(0, row["tckn"] or "")
        self.new_gorev_entry.delete(0, tk.END)
        self.new_gorev_entry.insert(0, row["gorev"] or "")
        self.new_birim_combo.set(row["birim"] or "")
        self.new_telefon_entry.delete(0, tk.END)
        self.new_telefon_entry.insert(0, row["telefon"] or "")
        self.new_eposta_entry.delete(0, tk.END)
        self.new_eposta_entry.insert(0, row["eposta"] or "")
        self.new_dogum_tarihi_entry.delete(0, tk.END)
        self.new_dogum_tarihi_entry.insert(0, row["dogum_tarihi"] or "")
        self.new_adres_entry.delete(0, tk.END)
        self.new_adres_entry.insert(0, row["adres"] or "")
        self.new_role_combo.set(row["role"] or "personel")

    def _add_user(self):
        data = self._collect_user_form_data(include_password=True)
        username = data["username"]
        password = data["password"]
        role = data["role"]
        tckn = data["tckn"]
        gorev = data["gorev"]
        birim = data["birim"]
        telefon = data["telefon"]
        eposta = data["eposta"]
        dogum_tarihi = data["dogum_tarihi"]
        adres = data["adres"]

        if len(username) < 3:
            messagebox.showwarning("Uyarı", "Kullanıcı adı en az 3 karakter olmalıdır.", parent=self)
            return
        if len(password) < 6:
            messagebox.showwarning("Uyarı", "Şifre en az 6 karakter olmalıdır.", parent=self)
            return
        if role not in ROLE_VALUES:
            messagebox.showwarning("Uyarı", "Geçerli bir rol seçin.", parent=self)
            return
        if tckn and (len(tckn) != 11 or not tckn.isdigit()):
            messagebox.showwarning("Uyarı", "TCKN 11 haneli sayı olmalıdır.", parent=self)
            return

        try:
            self.conn.execute(
                """
                INSERT INTO users
                (username, password_hash, role, tckn, kullanici_ad, gorev, birim, telefon, eposta, dogum_tarihi, adres, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    username,
                    hash_password(password),
                    role,
                    tckn or None,
                    username,
                    gorev or None,
                    birim or None,
                    telefon or None,
                    eposta or None,
                    dogum_tarihi or None,
                    adres or None,
                    now_iso(),
                ),
            )
            self.conn.commit()
        except sqlite3.IntegrityError:
            write_log(self.current_username, "USER_ADD", "FAIL", f"username={username}; reason=duplicate")
            messagebox.showerror("Hata", "Bu kullanıcı adı zaten var.", parent=self)
            return

        self._clear_new_user_form()
        self._load_users(refresh_cache=True)
        write_log(self.current_username, "USER_ADD", "OK", f"username={username}; role={role}")
        messagebox.showinfo("Bilgi", "Kullanıcı eklendi.", parent=self)

    def _collect_user_form_data(self, include_password=False):
        data = {
            "username": self.new_username_entry.get().strip(),
            "role": self.new_role_combo.get().strip(),
            "tckn": self.new_tckn_entry.get().strip(),
            "kullanici_ad": self.new_username_entry.get().strip(),
            "gorev": self.new_gorev_entry.get().strip(),
            "birim": self.new_birim_combo.get().strip(),
            "telefon": self.new_telefon_entry.get().strip(),
            "eposta": self.new_eposta_entry.get().strip(),
            "dogum_tarihi": self.new_dogum_tarihi_entry.get().strip(),
            "adres": self.new_adres_entry.get().strip(),
        }
        if include_password:
            data["password"] = self.new_password_entry.get().strip()
        return data

    def _validate_user_profile(self, username, role, tckn):
        if len(username) < 3:
            messagebox.showwarning("Uyarı", "Kullanıcı adı en az 3 karakter olmalıdır.", parent=self)
            return False
        if role not in ROLE_VALUES:
            messagebox.showwarning("Uyarı", "Geçerli bir rol seçin.", parent=self)
            return False
        if tckn and (len(tckn) != 11 or not tckn.isdigit()):
            messagebox.showwarning("Uyarı", "TCKN 11 haneli sayı olmalıdır.", parent=self)
            return False
        return True

    def _update_user_all_fields(self):
        if self.selected_user_id is None:
            messagebox.showwarning("Uyarı", "Güncellemek için önce bir kullanıcı seçin.", parent=self)
            return

        data = self._collect_user_form_data(include_password=False)
        username = data["username"]
        role = data["role"]
        tckn = data["tckn"]
        if not self._validate_user_profile(username, role, tckn):
            return

        row = self.conn.execute(
            "SELECT username, role, birim, kullanici_ad FROM users WHERE id = ?",
            (self.selected_user_id,),
        ).fetchone()
        if not row:
            messagebox.showerror("Hata", "Kullanıcı bulunamadı.", parent=self)
            return

        old_username = row["username"]
        old_role = row["role"]
        old_birim = row["birim"]
        old_kullanici_ad = row["kullanici_ad"] or old_username

        if old_username == self.current_username and old_role == "admin" and role != "admin":
            messagebox.showerror("Yetki", "Aktif admin kullanıcının rolu dusurulemez.", parent=self)
            return
        if old_role == "admin" and role != "admin" and self._admin_count() <= 1:
            messagebox.showerror("Yetki", "Sistemde en az bir admin kalmalıdır.", parent=self)
            return

        try:
            self.conn.execute(
                """
                UPDATE users
                SET username = ?,
                    role = ?,
                    tckn = ?,
                    kullanici_ad = ?,
                    gorev = ?,
                    birim = ?,
                    telefon = ?,
                    eposta = ?,
                    dogum_tarihi = ?,
                    adres = ?
                WHERE id = ?
                """,
                (
                    username,
                    role,
                    data["tckn"] or None,
                    data["kullanici_ad"] or None,
                    data["gorev"] or None,
                    data["birim"] or None,
                    data["telefon"] or None,
                    data["eposta"] or None,
                    data["dogum_tarihi"] or None,
                    data["adres"] or None,
                    self.selected_user_id,
                ),
            )
            new_birim = data["birim"] or None
            if old_birim != new_birim:
                ts_update = now_iso()
                norm_targets = set()
                if old_username:
                    norm_targets.add(self._normalize_person_text(old_username))
                if old_kullanici_ad:
                    norm_targets.add(self._normalize_person_text(old_kullanici_ad))

                if norm_targets:
                    rows = self.conn.execute(
                        """
                        SELECT id, kullanici
                        FROM bilgisayar
                        WHERE kullanici IS NOT NULL AND kullanici <> ''
                        """
                    ).fetchall()
                    for r in rows:
                        if self._normalize_person_text(r["kullanici"]) in norm_targets:
                            self.conn.execute(
                                """
                                UPDATE bilgisayar
                                SET birim = ?,
                                    updated_at = ?
                                WHERE id = ?
                                """,
                                (new_birim, ts_update, r["id"]),
                            )

                if old_birim:
                    self.conn.execute(
                        """
                        UPDATE bilgisayar
                        SET birim = ?,
                            updated_at = ?
                        WHERE birim = ?
                        """,
                        (new_birim, ts_update, old_birim),
                    )
            self.conn.commit()
        except sqlite3.IntegrityError:
            messagebox.showerror("Hata", "Kullanıcı adı zaten başka bir hesapta kullanılıyor.", parent=self)
            return

        if old_username == self.current_username:
            self.current_username = username

        self.selected_username = username
        self.selected_role = role
        self._load_users(refresh_cache=True)
        write_log(self.current_username, "USER_UPDATE_ALL", "OK", f"username={old_username}->{username}; role={old_role}->{role}")
        messagebox.showinfo("Bilgi", "Kullanıcı bilgileri güncellendi.", parent=self)

    def _clear_new_user_form(self):
        self.new_username_entry.delete(0, tk.END)
        self.new_password_entry.delete(0, tk.END)
        self.new_tckn_entry.delete(0, tk.END)
        self.new_gorev_entry.delete(0, tk.END)
        self.new_birim_combo.set("")
        self.new_telefon_entry.delete(0, tk.END)
        self.new_eposta_entry.delete(0, tk.END)
        self.new_dogum_tarihi_entry.delete(0, tk.END)
        self.new_adres_entry.delete(0, tk.END)
        self.new_role_combo.set("personel")

    def _toggle_new_password_visibility(self):
        self.new_password_entry.configure(show="" if self.show_new_password.get() else "*")

    def _toggle_reset_password_visibility(self):
        self.reset_password_entry.configure(show="" if self.show_reset_password.get() else "*")

    def _admin_count(self):
        row = self.conn.execute("SELECT COUNT(*) AS total FROM users WHERE role = 'admin'").fetchone()
        return int(row["total"]) if row else 0

    def _reset_password(self):
        if self.selected_user_id is None:
            messagebox.showwarning("Uyarı", "Önce bir kullanıcı seçin.", parent=self)
            return

        new_password = self.reset_password_entry.get().strip()
        if len(new_password) < 6:
            messagebox.showwarning("Uyarı", "Yeni şifre en az 6 karakter olmalıdır.", parent=self)
            return

        self.conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), self.selected_user_id),
        )
        self.conn.commit()
        self.reset_password_entry.delete(0, tk.END)
        write_log(self.current_username, "USER_PASSWORD_RESET", "OK", f"username={self.selected_username}")
        messagebox.showinfo("Bilgi", "şifre sıfırlandı.", parent=self)

    def _delete_user(self):
        if self.selected_user_id is None:
            messagebox.showwarning("Uyarı", "Önce bir kullanıcı seçin.", parent=self)
            return

        row = self.conn.execute(
            "SELECT username, role, tckn, kullanici_ad FROM users WHERE id = ?",
            (self.selected_user_id,),
        ).fetchone()
        if not row:
            messagebox.showerror("Hata", "Kullanıcı bulunamadı.", parent=self)
            return

        username = row["username"]
        role = row["role"]
        tckn = row["tckn"] or ""
        kullanici_ad = row["kullanici_ad"] or ""

        if username == self.current_username:
            messagebox.showerror("Yetki", "Aktif kullanıcı hesabi silinemez.", parent=self)
            return

        if role == "admin" and self._admin_count() <= 1:
            messagebox.showerror("Yetki", "Sistemde en az bir admin kalmalıdır.", parent=self)
            return

        asset_rows = self._get_user_assets_info(username, kullanici_ad, tckn)
        if asset_rows:
            asset_count = len(asset_rows)
            detail_lines = []
            max_items = 8
            for idx, r in enumerate(asset_rows):
                if idx >= max_items:
                    break
                tur = (r["tur"] or "").strip()
                marka = (r["marka"] or "").strip()
                model = (r["model"] or "").strip()
                sicil_no = (r["sicil_no"] or "").strip()
                line = f"{sicil_no} | {tur} {marka} {model}".strip()
                detail_lines.append(line)
            extra = asset_count - len(detail_lines)
            if extra > 0:
                detail_lines.append(f"+{extra} urun daha")
            detail_text = "\n".join(detail_lines)
            messagebox.showwarning(
                "Uyarı",
                "Bu kullanıcının üzerinde "
                f"{asset_count} adet zimmetli ürün var. Silmek için önce envanterden zimmeti kaldırın.\n\n"
                "Ürünler:\n"
                f"{detail_text}",
                parent=self,
            )
            return

        if not messagebox.askyesno("Onay", f"'{username}' kullanıcısı silinsin mi?", parent=self):
            return

        self.conn.execute("DELETE FROM users WHERE id = ?", (self.selected_user_id,))
        self.conn.commit()

        self.selected_user_id = None
        self.selected_username = ""
        self.selected_role = ""
        self.reset_password_entry.delete(0, tk.END)
        self.info_var.set("Seçili kullanıcı: -")
        self._load_users(refresh_cache=True)
        write_log(self.current_username, "USER_DELETE", "OK", f"username={username}")
        messagebox.showinfo("Bilgi", "Kullanıcı silindi.", parent=self)

    def _get_user_assets_info(self, username: str, kullanici_ad: str, tckn: str):
        raw_tckn = (tckn or "").strip()
        targets = set()
        if username:
            targets.add(self._normalize_person_text(username))
        if kullanici_ad:
            targets.add(self._normalize_person_text(kullanici_ad))
        targets.discard("")
        rows = self.conn.execute(
            """
            SELECT id, kullanici, tckn, sicil_no, tur, marka, model
            FROM bilgisayar
            WHERE (kullanici IS NOT NULL AND TRIM(kullanici) <> '')
               OR (tckn IS NOT NULL AND TRIM(tckn) <> '')
            """
        ).fetchall()
        matched_ids = set()
        matched_rows = []
        for r in rows:
            row_tckn = (r["tckn"] or "").strip()
            if raw_tckn and row_tckn and row_tckn == raw_tckn:
                if r["id"] not in matched_ids:
                    matched_ids.add(r["id"])
                    matched_rows.append(r)
                continue
            if targets:
                row_user = (r["kullanici"] or "").strip()
                if row_user and self._normalize_person_text(row_user) in targets:
                    if r["id"] not in matched_ids:
                        matched_ids.add(r["id"])
                        matched_rows.append(r)

        return matched_rows

    def secure_close(self):
        if not messagebox.askyesno("Güvenli Çıkış", "Kullanıcı Yönetimi penceresinden çıkılsın mı?", parent=self):
            return
        write_log(self.current_username, "USER_MANAGEMENT_EXIT", "OK")
        self.destroy()


class EnvanterApp:
    def __init__(self, root: tk.Tk, current_user):
        self.root = root
        self.current_user = current_user
        self.logout_requested = False
        self.exit_requested = False
        self._setup_style()
        self.root.title("Bilgisayar Envanter Uygulaması - Gelişmiş")
        self.root.geometry("1520x960")
        self.root.minsize(1120, 680)

        self.conn = _open_db()
        self.conn.row_factory = sqlite3.Row
        self._init_db()

        self.entries = {}
        self.selected_id = None
        self.sort_state = {}
        self.user_all_values = []
        self.user_combo = None
        self.user_var = tk.StringVar()
        self.user_suggest_win = None
        self.user_listbox = None
        self.user_listbox_max_items = 8
        self.user_suggest_visible = False
        self.suppress_user_suggest_count = 0
        self.suppress_user_suggest_until_key = False
        self.form_locked = True
        self.teslimat_durum_var = tk.StringVar(value="")
        self.teslimat_durum_combo = None

        self.search_var = tk.StringVar()
        self.search_after_id = None
        self.filter_birim_var = tk.StringVar(value=ALL_DEPARTMENTS)
        self.filter_durum_var = tk.StringVar(value=ALL_STATUSES)
        self.filter_tur_var = tk.StringVar(value=ALL_TYPES)
        self.filter_marka_var = tk.StringVar(value=ALL_BRANDS)
        self.filter_model_var = tk.StringVar(value=ALL_MODELS)
        self.filter_count_var = tk.StringVar(value="Filtre Sonucu: 0")
        self.asset_total_var = tk.StringVar(value="Toplam: 0")
        self.asset_aktif_var = tk.StringVar(value="Aktif: 0")
        self.asset_arizali_var = tk.StringVar(value="Arizali: 0")
        self.asset_pasif_var = tk.StringVar(value="Pasif: 0")
        self.asset_depo_var = tk.StringVar(value="Depo: 0")
        self.asset_serviste_var = tk.StringVar(value="Serviste: 0")
        self.asset_hurda_var = tk.StringVar(value="Hurda: 0")
        self.asset_devir_var = tk.StringVar(value="Devir: 0")
        self.asset_user_var = tk.StringVar(value="Kullanici: 0")
        self.type_total_var = tk.StringVar(value="Tur Toplam: 0")
        self.type_masaustu_var = tk.StringVar(value="Masaustu: 0")
        self.type_dizustu_var = tk.StringVar(value="Dizustu: 0")
        self.type_tablet_var = tk.StringVar(value="Tablet: 0")
        self.type_monitor_var = tk.StringVar(value="Monitor: 0")
        self.type_kulaklik_var = tk.StringVar(value="Kulaklik: 0")
        self.status_var = tk.StringVar(value="Hazir")
        self.asset_search_blob_cache = {}

        self._build_ui()
        try:
            self.user_var.trace_add("write", lambda *_: self._update_user_suggestions())
        except AttributeError:
            self.user_var.trace("w", lambda *_: self._update_user_suggestions())
        self._load_filter_options()
        self._load_records()

    def _init_db(self):
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bilgisayar (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sicil_no TEXT UNIQUE NOT NULL,
                tur TEXT NOT NULL,
                marka TEXT NOT NULL,
                model TEXT NOT NULL,
                seri_no TEXT UNIQUE NOT NULL,
                durum TEXT NOT NULL,
                gelis_tarih TEXT,
                islemci TEXT,
                bellek TEXT,
                hdd_kapasite TEXT,
                ssd_kapasite TEXT,
                olcu_birimi TEXT,
                fiyat TEXT,
                saglama_sekli TEXT,
                pc_adi TEXT,
                birim TEXT,
                kullanici TEXT,
                tckn TEXT,
                notlar TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        self._ensure_birim_nullable()

        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_birim ON bilgisayar(birim)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_durum ON bilgisayar(durum)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_updated_at ON bilgisayar(updated_at)")

        cols = [r["name"] for r in self.conn.execute("PRAGMA table_info(bilgisayar)").fetchall()]
        extra_cols = [
            "islemci", "bellek", "hdd_kapasite", "ssd_kapasite", "olcu_birimi", "fiyat", "saglama_sekli", "pc_adi",
            "tckn",
        ]
        for c in extra_cols:
            if c not in cols:
                self.conn.execute(f"ALTER TABLE bilgisayar ADD COLUMN {c} TEXT")

        self.conn.commit()

    def _ensure_birim_nullable(self):
        col_info = self.conn.execute("PRAGMA table_info(bilgisayar)").fetchall()
        birim_info = next((r for r in col_info if r["name"] == "birim"), None)
        if not birim_info or birim_info["notnull"] == 0:
            return

        self.conn.execute("BEGIN")
        try:
            self.conn.execute(
                """
                CREATE TABLE bilgisayar_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sicil_no TEXT UNIQUE NOT NULL,
                    tur TEXT NOT NULL,
                    marka TEXT NOT NULL,
                    model TEXT NOT NULL,
                    seri_no TEXT UNIQUE NOT NULL,
                    durum TEXT NOT NULL,
                    gelis_tarih TEXT,
                    islemci TEXT,
                    bellek TEXT,
                    hdd_kapasite TEXT,
                    ssd_kapasite TEXT,
                    olcu_birimi TEXT,
                    fiyat TEXT,
                    saglama_sekli TEXT,
                    pc_adi TEXT,
                    birim TEXT,
                    kullanici TEXT,
                    tckn TEXT,
                    notlar TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cols = [r["name"] for r in col_info]
            col_list = ", ".join(cols)
            self.conn.execute(
                f"INSERT INTO bilgisayar_new ({col_list}) SELECT {col_list} FROM bilgisayar"
            )
            self.conn.execute("DROP TABLE bilgisayar")
            self.conn.execute("ALTER TABLE bilgisayar_new RENAME TO bilgisayar")
            self.conn.execute("COMMIT")
        except sqlite3.Error:
            self.conn.execute("ROLLBACK")
            raise

    def _setup_style(self):
        self.palette = {
            "bg": "#f3f6fb",
            "card": "#ffffff",
            "text": "#1f2937",
            "muted": "#6b7280",
            "primary": "#0f766e",
            "primary_dark": "#115e59",
            "danger": "#b91c1c",
            "danger_dark": "#991b1b",
            "border": "#dbe2ea",
            "navy_blue": "#054894",
        }

        self.root.configure(bg=self.palette["bg"])
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        default_font = ("Segoe UI", 10)
        heading_font = ("Segoe UI Semibold", 10)
        self.root.option_add("*Font", default_font)

        style.configure("App.TFrame", background=self.palette["bg"])
        style.configure("Card.TFrame", background=self.palette["card"])
        style.configure(
            "Card.TLabelframe",
            background=self.palette["card"],
            bordercolor=self.palette["border"],
        )
        style.configure(
            "Card.TLabelframe.Label",
            background=self.palette["card"],
            foreground=self.palette["text"],
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "Security.TLabelframe",
            background=self.palette["card"],
            bordercolor=self.palette["primary"],
        )
        style.configure(
            "Security.TLabelframe.Label",
            background=self.palette["card"],
            foreground=self.palette["primary"],
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "Action.TLabelframe",
            background="#f8fafc",
            bordercolor=self.palette["border"],
        )
        style.configure(
            "Action.TLabelframe.Label",
            background="#f8fafc",
            foreground=self.palette["text"],
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "Title.TLabel",
            background=self.palette["bg"],
            foreground=self.palette["text"],
            font=("Segoe UI Semibold", 16),
        )
        style.configure(
            "Muted.TLabel",
            background=self.palette["bg"],
            foreground=self.palette["muted"],
        )
        style.configure(
            "Count.TLabel",
            background=self.palette["bg"],
            foreground=self.palette["navy_blue"],
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "CountMuted.TLabel",
            background=self.palette["bg"],
            foreground=self.palette["muted"],
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "Status.TLabel",
            background="#e8eef8",
            foreground="#1e3a8a",
            padding=(10, 6),
        )

        style.configure(
            "Primary.TButton",
            background=self.palette["primary"],
            foreground="white",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Primary.TButton", background=[("active", self.palette["primary_dark"])])

        style.configure(
            "Danger.TButton",
            background=self.palette["danger"],
            foreground="white",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Danger.TButton", background=[("active", self.palette["danger_dark"])])

        style.configure(
            "Soft.TButton",
            background="#e5e7eb",
            foreground="#111827",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Soft.TButton", background=[("active", "#d1d5db")])

        style.configure(
            "Success.TButton",
            background="#16a34a",
            foreground="white",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Success.TButton", background=[("active", "#15803d")])

        style.configure(
            "Clear.TButton",
            background="#e0f2fe",
            foreground="#075985",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Clear.TButton", background=[("active", "#bae6fd")])

        style.configure(
            "Export.TButton",
            background="#e0f2fe",
            foreground="#075985",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Export.TButton", background=[("active", "#bbf7d0")])

        style.configure(
            "Import.TButton",
            background="#e0f2fe",
            foreground="#075985",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Import.TButton", background=[("active", "#fed7aa")])

        style.configure(
            "Manage.TButton",
            background="#ede9fe",
            foreground="#5b21b6",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Manage.TButton", background=[("active", "#ddd6fe")])

        style.configure(
            "Report.TButton",
            background="#e0f2fe",
            foreground="#0c4a6e",
            padding=(12, 7),
            borderwidth=0,
        )
        style.map("Report.TButton", background=[("active", "#bae6fd")])

        style.configure(
            "Treeview",
            rowheight=28,
            font=default_font,
            background="white",
            fieldbackground="white",
        )
        style.configure(
            "Treeview.Heading",
            font=heading_font,
            background="#eaf0f7",
            foreground="#111827",
        )
        style.map(
            "Treeview",
            background=[("selected", "#cfe8ff")],
            foreground=[("selected", "#111827")],
        )

    def _style_tree_tags(self):
        self.tree.tag_configure("even", background="#ffffff")
        self.tree.tag_configure("odd", background="#f8fafc")
        self.tree.tag_configure("durum_aktif", foreground="#166534")
        self.tree.tag_configure("durum_pasif", foreground="#C82ADD")
        self.tree.tag_configure("durum_arizali", foreground="#9f1239")
        self.tree.tag_configure("durum_depo", foreground="#1d4ed8")
        self.tree.tag_configure("durum_serviste", foreground="#b45309")
        self.tree.tag_configure("durum_hurda", foreground="#837a01")
        self.tree.tag_configure("durum_devir", foreground="#f07625")

    def _build_ui(self):
        self._build_header()
        self._build_form()
        self._build_actions()
        self._build_filters()
        self._build_summaries()
        self._build_table()
        self._build_status_bar()

        self._apply_role_permissions()
        self._style_tree_tags()
        self._load_user_options()

        self.tree.bind("<<TreeviewSelect>>", self.on_select)

    def _build_header(self):
        header = ttk.Frame(self.root, style="App.TFrame", padding=(12, 12, 12, 4))
        header.pack(fill="x")
        ttk.Label(header, text="Bilgisayar Envanter Paneli", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Kayıt ekle, güncelle, filtrele ve raporla",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 0))

    def _build_form(self):
        top_frame = ttk.LabelFrame(self.root, text="Kayıt Bilgileri", padding=12, style="Card.TLabelframe")
        top_frame.pack(fill="x", padx=10, pady=8)

        fields = [
            ("Teslimat Durumu", "teslimat_durumu"),
            ("Sicil No", "sicil_no"),
            ("Tür", "tur"),
            ("Marka", "marka"),
            ("Model", "model"),
            ("Seri No", "seri_no"),
            ("Durum", "durum"),
            ("İşlemci", "islemci"),
            ("Bellek", "bellek"),
            ("HDD Kapasite", "hdd_kapasite"),
            ("SSD Kapasite", "ssd_kapasite"),
            ("Ölçü Birimi", "olcu_birimi"),
            ("Fiyat", "fiyat"),
            ("Sağlama Şekli", "saglama_sekli"),
            ("Geliş Tarihi (GG-AA-YYYY)", "gelis_tarih"),
            ("PC Adı", "pc_adi"),
            ("Kullanıcı", "kullanici"),
            ("TCKN", "tckn"),
            ("Birim", "birim"),
            ("Notlar", "notlar"),
        ]

        for i, (label_text, key) in enumerate(fields):
            row = i // 4
            col = (i % 4) * 2
            ttk.Label(top_frame, text=label_text).grid(
                row=row, column=col, sticky="w", padx=(0, 6), pady=5
            )

            if key == "teslimat_durumu":
                entry = ttk.Combobox(
                    top_frame,
                    width=26,
                    values=["", "Zimmet Ver", "Zimmet İade Al", "Servis Formu Hazırla"],
                    state="readonly",
                    textvariable=self.teslimat_durum_var,
                )
                entry.set("")
                entry.bind("<<ComboboxSelected>>", lambda _evt: self._on_teslimat_durum_change())
                entry.bind("<Return>", self._on_entry_enter_next)
                entry.bind("<KP_Enter>", self._on_entry_enter_next)
                self.teslimat_durum_combo = entry
            elif key == "durum":
                entry = ttk.Combobox(
                    top_frame,
                    width=24,
                    values=STATUS_VALUES,
                    state="readonly",
                )
                entry.set("AKTİF")
                entry.bind("<<ComboboxSelected>>", lambda _evt: self._on_durum_change())
                entry.bind("<Return>", self._on_entry_enter_next)
                entry.bind("<KP_Enter>", self._on_entry_enter_next)
            elif key == "tur":
                entry = ttk.Combobox(
                    top_frame,
                    width=26,
                    values=BILGISAYAR_TURU_VALUES,
                    state="readonly",
                )
                entry.set("")
                entry.bind("<Return>", self._on_entry_enter_next)
                entry.bind("<KP_Enter>", self._on_entry_enter_next)
            elif key == "birim":
                entry = ttk.Combobox(
                    top_frame,
                    width=26,
                    values=BIRIM_VALUES,
                    state="readonly",
                )
                entry.set("")
                entry.bind("<Return>", self._on_entry_enter_next)
                entry.bind("<KP_Enter>", self._on_entry_enter_next)
            elif key == "kullanici":
                entry = ttk.Entry(top_frame, width=26, textvariable=self.user_var)
                entry.bind("<KeyRelease>", self._on_user_entry_key)
                entry.bind("<Down>", self._on_user_entry_down)
                entry.bind("<Up>", self._on_user_entry_up)
                entry.bind("<Return>", self._on_user_entry_enter)
                entry.bind("<KP_Enter>", self._on_user_entry_enter)
                entry.bind("<Escape>", self._on_user_entry_escape, add="+")
                entry.bind("<Tab>", self._on_user_entry_tab)
                entry.bind("<Shift-Tab>", self._on_user_entry_shift_tab)
                entry.bind("<Control-BackSpace>", self._on_user_entry_ctrl_backspace)
                entry.bind("<FocusIn>", lambda _evt: self._show_user_suggestions())
                entry.bind("<FocusOut>", self._on_user_entry_focus_out)
            elif key == "tckn":
                entry = ttk.Entry(top_frame, width=26)
                entry.bind("<KeyRelease>", self._on_tckn_entry_key)
                entry.bind("<Return>", self._on_tckn_entry_enter)
                entry.bind("<KP_Enter>", self._on_tckn_entry_enter)
                entry.bind("<FocusOut>", self._on_tckn_entry_focus_out)
            else:
                entry = ttk.Entry(top_frame, width=26)
                entry.bind("<Return>", self._on_entry_enter_next)
                entry.bind("<KP_Enter>", self._on_entry_enter_next)

            entry.grid(row=row, column=col + 1, sticky="ew", padx=(0, 12), pady=5)
            if key != "teslimat_durumu":
                self.entries[key] = entry

        for c in range(8):
            top_frame.columnconfigure(c, weight=1)

    def _build_actions(self):
        action_frame = ttk.LabelFrame(self.root, text="Islemler", padding=(12, 8), style="Action.TLabelframe")
        action_frame.pack(fill="x", padx=10, pady=(4, 6))

        ttk.Button(action_frame, text="Ekle", command=self.add_record, style="Primary.TButton").pack(side="left", padx=3, pady=8)
        ttk.Button(action_frame, text="Güncelle", command=self.update_record, style="Primary.TButton").pack(side="left", padx=3, pady=8)
        self.btn_delete = ttk.Button(action_frame, text="Sil", command=self.delete_record, style="Danger.TButton")
        self.btn_delete.pack(side="left", padx=3, pady=8)
        ttk.Button(
            action_frame, text="⟲ Temizle", command=self.clear_form, style="Clear.TButton", width=14
        ).pack(side="left", padx=6, pady=6)

        self.tools_menu_btn = ttk.Menubutton(
            action_frame, text="Araçlar ▾", style="Soft.TButton", width=14
        )
        self.tools_menu = tk.Menu(self.tools_menu_btn, tearoff=0)
        self.tools_menu_btn["menu"] = self.tools_menu

        self.tools_menu_entries = {}
        self.tools_menu.add_command(label="🗄 Yedekle", command=self.backup_files)
        self.tools_menu_entries["backup"] = (self.tools_menu, self.tools_menu.index("end"))
        self.tools_menu.add_command(label="📍 Yol Bilgisi", command=self.show_storage_paths)
        self.tools_menu_entries["paths"] = (self.tools_menu, self.tools_menu.index("end"))
        self.tools_menu.add_separator()
        self.tools_menu.add_command(label="⬆ İçe Aktar", command=self.import_data)
        self.tools_menu_entries["import"] = (self.tools_menu, self.tools_menu.index("end"))
        self.tools_menu.add_command(label="⬇ Dışa Aktar", command=self.export_data_dialog)
        self.tools_menu_entries["export"] = (self.tools_menu, self.tools_menu.index("end"))
        self.tools_menu.add_separator()
        self.tools_menu.add_command(label="🧩 Toplu Düzelt", command=self.open_bulk_update_dialog)
        self.tools_menu_entries["bulk_update"] = (self.tools_menu, self.tools_menu.index("end"))
        self.tools_menu.add_separator()
        self.reports_menu = tk.Menu(self.tools_menu, tearoff=0)
        self.reports_menu.add_command(label="📊 Özet Rapor", command=self.show_report_preview)
        self.tools_menu_entries["report"] = (self.reports_menu, self.reports_menu.index("end"))
        self.reports_menu.add_command(label="👤 Kullanıcı Raporu", command=self.show_user_summary_report)
        self.tools_menu_entries["user_report"] = (self.reports_menu, self.reports_menu.index("end"))
        self.reports_menu.add_command(label="📦 Stok Raporu", command=self.show_stock_report)
        self.tools_menu_entries["stock_report"] = (self.reports_menu, self.reports_menu.index("end"))
        self.reports_menu.add_command(label="🧾 Zimmet Geçmişi", command=self.show_zimmet_log_preview)
        self.tools_menu_entries["log_report"] = (self.reports_menu, self.reports_menu.index("end"))
        self.tools_menu.add_cascade(label="📂 Raporlar", menu=self.reports_menu)
        self.tools_menu.add_separator()
        self.tools_menu.add_command(label="🧑‍💼 Kullanıcı Yönetimi", command=self.open_user_management)
        self.tools_menu_entries["users"] = (self.tools_menu, self.tools_menu.index("end"))

        self.tools_menu_btn.pack(side="left", padx=(12, 6), pady=6)
        self.btn_logout = ttk.Button(
            action_frame,
            text="ÇIKIŞ",
            command=self.secure_logout,
            style="Danger.TButton",
        )
        self.btn_logout.pack(side="right", padx=6, pady=6)

    def _build_filters(self):
        search_frame = ttk.Frame(self.root, padding=(10, 2), style="App.TFrame")
        search_frame.pack(fill="x")

        ttk.Label(search_frame, text="Ara:").pack(side="left", padx=(0, 6))
        search_entry = ttk.Entry(search_frame, textvariable=self.search_var, width=30)
        search_entry.pack(side="left", padx=(0, 6))
        ttk.Label(search_frame, textvariable=self.filter_count_var, style="Count.TLabel").pack(
            side="left", padx=(6, 0)
        )
        self._bind_search_change()
        search_entry.bind("<Return>", lambda _evt: self._trigger_search_reload())

        filter_frame = ttk.Frame(self.root, padding=(10, 0), style="App.TFrame")
        filter_frame.pack(fill="x")

        ttk.Label(filter_frame, text="Birim:").pack(side="left", padx=(0, 6))
        self.filter_birim = ttk.Combobox(
            filter_frame, textvariable=self.filter_birim_var, state="readonly", width=24
        )
        self.filter_birim.pack(side="left", padx=(0, 14))
        self.filter_birim.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_filters_and_records())

        ttk.Label(filter_frame, text="Durum:").pack(side="left", padx=(0, 6))
        self.filter_durum = ttk.Combobox(
            filter_frame,
            textvariable=self.filter_durum_var,
            state="readonly",
            width=20,
            values=[ALL_STATUSES, *STATUS_VALUES],
        )
        self.filter_durum.pack(side="left", padx=(0, 14))
        self.filter_durum.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_filters_and_records())

        ttk.Label(filter_frame, text="Tür:").pack(side="left", padx=(0, 6))
        self.filter_tur = ttk.Combobox(
            filter_frame,
            textvariable=self.filter_tur_var,
            state="readonly",
            width=18,
        )
        self.filter_tur.pack(side="left", padx=(0, 14))
        self.filter_tur.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_filters_and_records())

        ttk.Label(filter_frame, text="Marka:").pack(side="left", padx=(0, 6))
        self.filter_marka = ttk.Combobox(
            filter_frame,
            textvariable=self.filter_marka_var,
            state="readonly",
            width=20,
        )
        self.filter_marka.pack(side="left", padx=(0, 14))
        self.filter_marka.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_filters_and_records())

        ttk.Label(filter_frame, text="Model:").pack(side="left", padx=(0, 6))
        self.filter_model = ttk.Combobox(
            filter_frame,
            textvariable=self.filter_model_var,
            state="readonly",
            width=20,
        )
        self.filter_model.pack(side="left", padx=(0, 14))
        self.filter_model.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_filters_and_records())

        ttk.Button(filter_frame, text="Filtreyi Temizle", command=self.clear_filters, style="Soft.TButton").pack(side="left", padx=3)

    def _build_summaries(self):
        summary_frame = ttk.Frame(self.root, padding=(10, 4), style="App.TFrame")
        summary_frame.pack(fill="x")
        ttk.Label(summary_frame, textvariable=self.asset_total_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_aktif_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_arizali_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_pasif_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_depo_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_serviste_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_hurda_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_devir_var, style="CountMuted.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary_frame, textvariable=self.asset_user_var, style="Count.TLabel").pack(side="left")

        type_summary_frame = ttk.Frame(self.root, padding=(10, 0, 10, 4), style="App.TFrame")
        type_summary_frame.pack(fill="x")
        ttk.Label(type_summary_frame, textvariable=self.type_total_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(type_summary_frame, textvariable=self.type_masaustu_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(type_summary_frame, textvariable=self.type_dizustu_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(type_summary_frame, textvariable=self.type_tablet_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(type_summary_frame, textvariable=self.type_monitor_var, style="Count.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(type_summary_frame, textvariable=self.type_kulaklik_var, style="Count.TLabel").pack(side="left")

    def _build_table(self):
        table_frame = ttk.Frame(self.root, padding=10, style="Card.TFrame")
        table_frame.pack(fill="both", expand=True)

        self.columns = (
            "id",
            "kullanici",
            "tckn",
            "birim",
            "sicil_no",
            "tur",
            "marka",
            "model",
            "seri_no",
            "durum",
            "gelis_tarih",
            "islemci",
            "bellek",
            "hdd_kapasite",
            "ssd_kapasite",
            "olcu_birimi",
            "fiyat",
            "saglama_sekli",
            "pc_adi",
            "notlar",
            "updated_at",
        )
        self.tree = ttk.Treeview(table_frame, columns=self.columns, show="headings", height=16)

        headings = {
            "id": "ID",
            "kullanici": "Kullanıcı Adı",
            "tckn": "TCKN",
            "birim": "Birimi",
            "sicil_no": "Sicil No",
            "tur": "Tür",
            "marka": "Marka",
            "model": "Model",
            "seri_no": "Seri No",
            "durum": "Durum",
            "gelis_tarih": "Geliş Tarihi",
            "islemci": "İşlemci",
            "bellek": "Bellek",
            "hdd_kapasite": "HDD Kapasite",
            "ssd_kapasite": "SSD Kapasite",
            "olcu_birimi": "Ölçü Birimi",
            "fiyat": "Fiyat",
            "saglama_sekli": "Sağlama Şekli",
            "pc_adi": "PC Adı",
            "notlar": "Notlar",
            "updated_at": "Güncelleme",
        }

        widths = {
            "id": 55,
            "kullanici": 120,
            "tckn": 120,
            "birim": 130,
            "sicil_no": 120,
            "tur": 120,
            "marka": 160,
            "model": 160,
            "seri_no": 140,
            "durum": 100,
            "gelis_tarih": 110,
            "islemci": 140,
            "bellek": 110,
            "hdd_kapasite": 120,
            "ssd_kapasite": 120,
            "olcu_birimi": 110,
            "fiyat": 110,
            "saglama_sekli": 120,
            "pc_adi": 130,
            "notlar": 220,
            "updated_at": 160,
        }

        self.column_headings = headings
        self.column_widths = widths
        self._col_index_map = {name: idx for idx, name in enumerate(self.columns)}

        for col in self.columns:
            self.tree.heading(col, text=headings[col], command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=widths[col], anchor="center")

        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")

        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

    def _build_status_bar(self):
        status_bar = ttk.Label(self.root, textvariable=self.status_var, anchor="w", style="Status.TLabel")
        status_bar.pack(fill="x", side="bottom", padx=10, pady=(0, 10))
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind_all("<Escape>", self._on_global_escape, add="+")
        self._set_form_state(editable=False)

    def _apply_role_permissions(self):
        if self.current_user.get("role") != "admin":
            self.btn_delete.state(["disabled"])
            if hasattr(self, "tools_menu") and hasattr(self, "tools_menu_entries"):
                for key in (
                    "backup",
                    "bulk_update",
                    "export",
                    "import",
                    "report",
                    "user_report",
                    "stock_report",
                    "log_report",
                    "users",
                ):
                    entry = self.tools_menu_entries.get(key)
                    if entry is not None:
                        menu, idx = entry
                        menu.entryconfig(idx, state="disabled")

    def export_data_dialog(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Dışa aktarma sadece admin kullanıcıya açıktır.")
            return
        if not self.tree.get_children():
            messagebox.showwarning("Uyarı", "Dışa aktarılacak kayıt yok.")
            return

        choice = messagebox.askyesnocancel(
            "Dışa Aktar",
            "Excel olarak kaydetmek ister misiniz?\n\nEvet: Excel (XLSX)\nHayır: CSV",
        )
        if choice is None:
            return
        if choice:
            self.export_excel()
        else:
            self.export_csv()

    def backup_files(self):
        ts_value = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = Path(BASE_DIR) / "yedek"
        try:
            backup_dir.mkdir(exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Hata", f"Yedek klasoru olusturulamadi:\n{exc}")
            return

        results = []
        warnings = []

        db_src = Path(DB_NAME)
        db_dest = backup_dir / f"{db_src.stem}_{ts_value}{db_src.suffix}"
        try:
            if getattr(self, "conn", None):
                dest_conn = sqlite3.connect(str(db_dest))
                with dest_conn:
                    self.conn.backup(dest_conn)
                dest_conn.close()
            else:
                shutil.copy2(db_src, db_dest)
            results.append(str(db_dest))
        except Exception as exc:
            warnings.append(f"Veritabanı yedeklenemedi: {exc}")

        py_src = Path(__file__).resolve() if "__file__" in globals() else None
        if py_src and py_src.exists():
            py_dest = backup_dir / f"{py_src.stem}_{ts_value}{py_src.suffix}"
            try:
                shutil.copy2(py_src, py_dest)
                results.append(str(py_dest))
            except Exception as exc:
                warnings.append(f"Python dosyası yedeklenemedi: {exc}")
        else:
            warnings.append("Python dosyası bulunamadı; .py yedegi alinmadi.")

        if results:
            messagebox.showinfo(
                "Bilgi",
                "Yedekleme tamamlandi.\n\n" + "\n".join(results),
            )
        if warnings:
            messagebox.showwarning(
                "Uyarı",
                "Bazi yedekler alinmadi:\n\n" + "\n".join(warnings),
            )

    def show_storage_paths(self):
        backup_dir = Path(BASE_DIR) / "yedek"
        messagebox.showinfo(
            "Yol Bilgisi",
            "Aktif veritabani:\n"
            f"{DB_NAME}\n\n"
            "Yedek klasoru:\n"
            f"{backup_dir}\n\n"
            "Log dosyasi:\n"
            f"{LOG_FILE}\n\n"
            "Merkezi config:\n"
            f"{_central_config_path()}\n\n"
            "Merkezi yol metin dosyasi:\n"
            f"{_central_path_text_file()}\n\n"
            "Kullanici config:\n"
            f"{_user_config_path()}",
        )

    def open_user_management(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Kullanıcı yonetimi sadece admin kullanıcıya açıktır.")
            return

        write_log(self.current_user["username"], "USER_MANAGEMENT_OPEN", "OK")
        dialog = UserManagementDialog(self.root, self.conn, self.current_user["username"])
        self.root.wait_window(dialog)
        self._refresh_data()

    def secure_logout(self):
        if not messagebox.askyesno("Çıkış", "Uygulamadan çıkılsın mı?"):
            return
        self.exit_requested = True
        write_log(self.current_user["username"], "EXIT", "OK")
        self.on_close()

    def _bind_search_change(self):
        try:
            self.search_var.trace_add("write", lambda *_: self._schedule_search_reload())
        except AttributeError:
            self.search_var.trace("w", lambda *_: self._schedule_search_reload())

    def _schedule_search_reload(self):
        if self.search_after_id:
            self.root.after_cancel(self.search_after_id)
        self.search_after_id = self.root.after(SEARCH_DEBOUNCE_MS, self._trigger_search_reload)

    def _trigger_search_reload(self):
        if self.search_after_id:
            self.root.after_cancel(self.search_after_id)
            self.search_after_id = None
        self._refresh_filters_and_records()

    def _refresh_filters_and_records(self):
        self._load_filter_options()
        self._load_records()

    def _refresh_data(self, clear_form=False):
        self.asset_search_blob_cache = {}
        self._load_filter_options()
        self._load_user_options()
        self._load_records()
        if clear_form:
            self.clear_form()

    def _set_form_state(self, editable: bool):
        self.form_locked = not editable
        for key, entry in self.entries.items():
            if isinstance(entry, ttk.Combobox):
                if key in ("durum", "tur", "birim"):
                    entry.configure(state="readonly" if editable else "disabled")
                else:
                    entry.configure(state="normal" if editable else "disabled")
            else:
                entry.configure(state="normal" if editable else "readonly")
        if self.teslimat_durum_combo is not None:
            # Teslimat durumu secimi her zaman gorunur/etkilesimli olsun.
            self.teslimat_durum_combo.configure(state="readonly")

    def _ensure_editable(self, action_label: str, auto_continue: bool = False):
        if not self.form_locked:
            return True
        if self._ask_two_choice(
            "Form Kilidi",
            f"Bu kayıt şu anda düzenlemeye kapalı. {action_label} işlemini tamamlamak için form alanlarının kilidi açılsın mı?",
            "Kilidi Aç",
            "Vazgeç",
        ):
            self._set_form_state(editable=True)
            return auto_continue
        return False

    def _ask_two_choice(
        self,
        title: str,
        message: str,
        confirm_text: str,
        cancel_text: str,
        confirm_style: str = "Primary.TButton",
        cancel_style: str = "Soft.TButton",
        confirm_right: bool = True,
        return_confirms: bool = True,
    ):
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        result = {"value": False}

        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text=message, wraplength=420, justify="left").pack(anchor="w", pady=(0, 12))

        def confirm():
            result["value"] = True
            dialog.destroy()

        def cancel():
            dialog.destroy()

        button_row = ttk.Frame(frame)
        button_row.pack(fill="x")
        confirm_button = ttk.Button(
            button_row, text=confirm_text, command=confirm, style=confirm_style, width=14
        )
        cancel_button = ttk.Button(button_row, text=cancel_text, command=cancel, style=cancel_style, width=14)
        if confirm_right:
            confirm_button.pack(side="right", padx=(6, 0))
            cancel_button.pack(side="right")
        else:
            cancel_button.pack(side="right", padx=(6, 0))
            confirm_button.pack(side="right")

        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.bind("<Escape>", lambda _event: cancel())
        dialog.bind("<Return>", lambda _event: confirm() if return_confirms else cancel())
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() // 2) - (dialog.winfo_width() // 2)
        y = self.root.winfo_rooty() + (self.root.winfo_height() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        dialog.wait_window()
        return result["value"]

    def _form_data(self):
        data = {k: v.get().strip() for k, v in self.entries.items()}
        teslimat_val = (self.teslimat_durum_var.get() or "").strip()
        if teslimat_val == "Zimmet İade Al":
            data["kullanici"] = ""
            data["tckn"] = ""
            data["birim"] = "BİLGİ İŞLEM VE İLETİŞİM TAKIMI"
            data["durum"] = "DEPO"
        # Kullanıcı ve TCKN doluysa durum otomatik AKTİF olsun.
        if teslimat_val != "Servis Formu Hazırla" and data.get("kullanici") and data.get("tckn"):
            data["durum"] = "AKTİF"
            durum_entry = self.entries.get("durum")
            if durum_entry is not None:
                if hasattr(durum_entry, "set"):
                    durum_entry.set("AKTİF")
                else:
                    durum_entry.delete(0, tk.END)
                    durum_entry.insert(0, "AKTİF")
        normalized_date = self._normalize_date(data.get("gelis_tarih", ""))
        if normalized_date is not None:
            data["gelis_tarih"] = normalized_date
        return data

    def _set_entry(self, key, value):
        if key == "durum":
            self.entries[key].set(value or "AKTİF")
            return
        if key == "tur":
            self.entries[key].set(value or "")
            return
        if key == "birim":
            self.entries[key].set(value or "")
            return
        if key == "kullanici":
            self.entries[key].delete(0, tk.END)
            self.entries[key].insert(0, value or "")
            return
        self.entries[key].delete(0, tk.END)
        self.entries[key].insert(0, value or "")

    def _normalize_date(self, value: str):
        value = (value or "").strip()
        if not value:
            return ""

        formats = ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%Y")
        for fmt in formats:
            try:
                return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None

    def _validate_date(self, value: str):
        return self._normalize_date(value) is not None

    def _is_valid_tckn(self, value: str):
        if not value:
            return True
        return value.isdigit() and len(value) == 11

    def _is_valid_seri_no(self, value: str):
        value = (value or "").strip()
        if not value:
            return False
        if len(value) < 3 or len(value) > 50:
            return False
        allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_/ .")
        return all(ch in allowed for ch in value)

    def _check_asset_duplicates(self, sicil_no: str, seri_no: str, exclude_id=None):
        sicil_no = (sicil_no or "").strip()
        seri_no = (seri_no or "").strip()
        dup_sicil = None
        dup_seri = None
        if sicil_no:
            row = self.conn.execute(
                "SELECT id FROM bilgisayar WHERE sicil_no = ?",
                (sicil_no,),
            ).fetchone()
            if row and (exclude_id is None or row["id"] != exclude_id):
                dup_sicil = row["id"]
        if seri_no:
            row = self.conn.execute(
                "SELECT id FROM bilgisayar WHERE seri_no = ?",
                (seri_no,),
            ).fetchone()
            if row and (exclude_id is None or row["id"] != exclude_id):
                dup_seri = row["id"]
        return dup_sicil, dup_seri

    def _validate(self, data, is_update=False):
        for field in REQUIRED_FIELDS:
            if not data[field]:
                messagebox.showwarning("Uyarı", "Zorunlu alanlar boş bırakılamaz.")
                return False

        teslimat = (self.teslimat_durum_var.get() or "").strip()
        if teslimat == "Zimmet Ver":
            if not data.get("kullanici") or not data.get("tckn") or not data.get("birim"):
                messagebox.showwarning("Uyarı", "Zimmet Ver için kullanıcı, TCKN ve birim zorunludur.")
                return False

        if not self._validate_date(data["gelis_tarih"]):
            messagebox.showwarning("Uyarı", "Geliş tarihi YYYY-AA-GG veya GG-AA-YYYY formatında olmalıdır.")
            return False

        tckn = (data.get("tckn") or "").strip()
        if tckn and not self._is_valid_tckn(tckn):
            messagebox.showwarning("Uyarı", "TCKN 11 haneli sayı olmalıdır.")
            return False

        seri_no = (data.get("seri_no") or "").strip()
        if not self._is_valid_seri_no(seri_no):
            messagebox.showwarning(
                "Uyarı",
                "Seri No en az 3, en fazla 50 karakter olmalı ve yalnızca harf/sayı, boşluk ve -_/ . içermelidir.",
            )
            return False

        if is_update and self.selected_id is None:
            messagebox.showwarning("Uyarı", "Güncelleme için önce bir kayıt seçin.")
            return False

        exclude_id = self.selected_id if is_update else None
        dup_sicil, dup_seri = self._check_asset_duplicates(data.get("sicil_no", ""), seri_no, exclude_id=exclude_id)
        if dup_sicil or dup_seri:
            parts = []
            if dup_sicil:
                parts.append("Sicil No zaten kayıtlı.")
            if dup_seri:
                parts.append("Seri No zaten kayıtlı.")
            messagebox.showwarning("Uyarı", " ".join(parts))
            return False

        return True

    def _handle_iade_condition_check(self, data):
        teslimat = (self.teslimat_durum_var.get() or "").strip()
        if teslimat != "Zimmet İade Al":
            return True

        has_issue = self._ask_two_choice(
            "İade Ürün Kontrolü",
            "İade edilen üründe eksik parça, fiziksel hasar veya not edilmesi gereken başka bir durum var mı?",
            "Sorun Var",
            "Sorun Yok",
            confirm_style="Soft.TButton",
            cancel_style="Success.TButton",
            confirm_right=False,
            return_confirms=False,
        )
        if not has_issue:
            return True

        description = self._open_iade_condition_dialog()
        if description is None:
            return False

        current_notes = (data.get("notlar") or "").strip()
        condition_note = f"İade kontrol açıklaması ({now_iso()}): {description}"
        data["notlar"] = f"{current_notes}\n{condition_note}".strip() if current_notes else condition_note

        notes_entry = self.entries.get("notlar")
        if notes_entry is not None:
            notes_entry.delete(0, tk.END)
            notes_entry.insert(0, data["notlar"])
        return True

    def _open_iade_condition_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("İade Kontrol Açıklaması")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="Eksiklik, fiziksel zarar veya diğer durumu açıklayın:",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 8))

        text_widget = tk.Text(frame, width=64, height=8, wrap="word")
        text_widget.pack(fill="both", expand=True)

        result = {"value": None}

        def save_description():
            description = text_widget.get("1.0", tk.END).strip()
            if not description:
                messagebox.showwarning("Uyarı", "Açıklama boş olamaz.", parent=dialog)
                return
            result["value"] = description
            dialog.destroy()

        def cancel_dialog():
            dialog.destroy()

        button_row = ttk.Frame(frame)
        button_row.pack(fill="x", pady=(10, 0))
        ttk.Button(button_row, text="Kaydet", command=save_description, style="Primary.TButton", width=12).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(button_row, text="Vazgeç", command=cancel_dialog, style="Soft.TButton", width=12).pack(side="right")

        dialog.bind("<Escape>", lambda _event: cancel_dialog())
        text_widget.focus_set()

        dialog.update_idletasks()
        w = dialog.winfo_reqwidth()
        h = dialog.winfo_reqheight()
        x = (dialog.winfo_screenwidth() - w) // 2
        y = (dialog.winfo_screenheight() - h) // 2
        dialog.geometry(f"{w}x{h}+{x}+{y}")
        dialog.wait_window()
        return result["value"]

    def _db_payload(self, data):
        payload = []
        for key in DATA_FIELDS:
            value = data.get(key, "")
            if key in REQUIRED_FIELDS:
                payload.append(value)
            else:
                payload.append(value or None)
        return tuple(payload)

    def _insert_record(self, data, ts):
        self.conn.execute(
            """
            INSERT INTO bilgisayar
            (sicil_no, tur, marka, model, seri_no, durum, gelis_tarih, 
             islemci, bellek, hdd_kapasite, ssd_kapasite, olcu_birimi, fiyat, saglama_sekli, pc_adi, birim, kullanici, tckn, notlar,
             created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*self._db_payload(data), ts, ts),
        )

    def _update_record(self, record_id, data, ts):
        self.conn.execute(
            """
            UPDATE bilgisayar
            SET sicil_no = ?,
                tur = ?,
                marka = ?,
                model = ?,
                seri_no = ?,
                
                durum = ?,
                gelis_tarih = ?,
                
                islemci = ?,
                bellek = ?,
                hdd_kapasite = ?,
                ssd_kapasite = ?,
                olcu_birimi = ?,
                fiyat = ?,
                saglama_sekli = ?,
                pc_adi = ?,
                birim = ?,
                kullanici = ?,
                tckn = ?,
                notlar = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (*self._db_payload(data), ts, record_id),
        )

    def add_record(self):
        if not self._ensure_editable("Yeni kayıt eklemek"):
            return
        self._apply_teslimat_durum_to_form()
        teslimat_value = (self.teslimat_durum_var.get() or "").strip()
        data = self._form_data()
        if not self._validate(data):
            return
        if not self._handle_iade_condition_check(data):
            return

        ts = now_iso()
        try:
            self._insert_record(data, ts)
            self.conn.commit()
            self._log_teslimat_action(data, None, teslimat_value)
            self._refresh_data(clear_form=True)
            self._set_form_state(editable=False)
            write_log(self.current_user["username"], "ASSET_ADD", "OK", f"sicil_no={data['sicil_no']}; seri_no={data['seri_no']}")
            if teslimat_value == "Zimmet Ver":
                if messagebox.askyesno("Zimmet Formu", "Zimmet formu oluşturulsun mu?"):
                    try:
                        self._export_zimmet_form_excel(data, ts)
                    except Exception as exc:
                        write_log(self.current_user["username"], "EXPORT_ZIMMET_FORM_XLSX", "FAIL", f"error={exc}")
                        messagebox.showerror("Hata", f"Zimmet formu oluşturulamadı:\n{exc}")
            elif teslimat_value == "Servis Formu Hazırla":
                if messagebox.askyesno("Servis Formu", "Servis kabul formu oluşturulsun mu?"):
                    try:
                        self._export_servis_form_excel(data, ts)
                    except Exception as exc:
                        write_log(self.current_user["username"], "EXPORT_SERVIS_FORM_XLSX", "FAIL", f"error={exc}")
                        messagebox.showerror("Hata", f"Servis formu oluşturulamadı:\n{exc}")
            messagebox.showinfo("Bilgi", "Kayıt eklendi.")
        except sqlite3.IntegrityError:
            write_log(self.current_user["username"], "ASSET_ADD", "FAIL", f"sicil_no={data['sicil_no']}; seri_no={data['seri_no']}; reason=integrity")
            messagebox.showerror("Hata", "Sicil No veya Seri No zaten kayıtlı.")

    def update_record(self):
        if not self._ensure_editable("Güncelleme yapmak"):
            return
        self._apply_teslimat_durum_to_form()
        teslimat_value = (self.teslimat_durum_var.get() or "").strip()
        data = self._form_data()
        if not self._validate(data, is_update=True):
            return
        if not self._handle_iade_condition_check(data):
            return

        try:
            record_id = self.selected_id
            old_row = self.conn.execute(
                "SELECT sicil_no, seri_no, kullanici, tckn, birim, notlar FROM bilgisayar WHERE id = ?",
                (record_id,),
            ).fetchone()
            self._update_record(self.selected_id, data, now_iso())
            self.conn.commit()
            self._log_teslimat_action(data, old_row, teslimat_value)
            self._refresh_data()
            self._set_form_state(editable=False)
            write_log(self.current_user["username"], "ASSET_UPDATE", "OK", f"id={record_id}; sicil_no={data['sicil_no']}")
            if teslimat_value == "Zimmet Ver":
                if messagebox.askyesno("Zimmet Formu", "Zimmet formu oluşturulsun mu?"):
                    try:
                        self._export_zimmet_form_excel(data, now_iso())
                    except Exception as exc:
                        write_log(self.current_user["username"], "EXPORT_ZIMMET_FORM_XLSX", "FAIL", f"error={exc}")
                        messagebox.showerror("Hata", f"Zimmet formu oluşturulamadı:\n{exc}")
            elif teslimat_value == "Servis Formu Hazırla":
                if messagebox.askyesno("Servis Formu", "Servis kabul formu oluşturulsun mu?"):
                    try:
                        self._export_servis_form_excel(data, now_iso())
                    except Exception as exc:
                        write_log(self.current_user["username"], "EXPORT_SERVIS_FORM_XLSX", "FAIL", f"error={exc}")
                        messagebox.showerror("Hata", f"Servis formu oluşturulamadı:\n{exc}")
            messagebox.showinfo("Bilgi", "Kayıt güncellendi.")
        except sqlite3.IntegrityError:
            write_log(self.current_user["username"], "ASSET_UPDATE", "FAIL", "reason=integrity")
            messagebox.showerror("Hata", "Sicil No veya Seri No başka bir kayıtta kullanılıyor.")

    def delete_record(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Silme islemi sadece admin kullanıcıya açıktır.")
            return

        if self.selected_id is None:
            messagebox.showwarning("Uyarı", "Silmek için önce bir kayıt seçin.")
            return

        if not messagebox.askyesno("Onay", "Seçili kayıt silinsin mi?"):
            return

        row = self.conn.execute("SELECT sicil_no FROM bilgisayar WHERE id = ?", (self.selected_id,)).fetchone()
        deleted_id = self.selected_id
        self.conn.execute("DELETE FROM bilgisayar WHERE id = ?", (self.selected_id,))
        self.conn.commit()
        self._refresh_data(clear_form=True)
        detail = f"id={deleted_id}"
        if row:
            detail += f"; sicil_no={row['sicil_no']}"
        write_log(self.current_user["username"], "ASSET_DELETE", "OK", detail)
        messagebox.showinfo("Bilgi", "Kayıt silindi.")

    def open_bulk_update_dialog(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Toplu düzeltme sadece admin kullanıcıya açıktır.")
            return

        field_labels = [
            ("Marka", "marka"),
            ("Model", "model"),
            ("Birim", "birim"),
            ("Kullanıcı", "kullanici"),
            ("Geliş Tarihi", "gelis_tarih"),
            ("Tür", "tur"),
            ("Durum", "durum"),
            ("Seri No", "seri_no"),
            ("Sicil No", "sicil_no"),
            ("TCKN", "tckn"),
            ("Notlar", "notlar"),
        ]
        label_by_field = {f: l for l, f in field_labels}
        field_values = [l for l, _f in field_labels]

        dialog = tk.Toplevel(self.root)
        dialog.title("Toplu Düzeltme")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Alan").grid(row=0, column=0, sticky="w", pady=(0, 6))
        field_var = tk.StringVar(value=field_values[0])
        field_combo = ttk.Combobox(frame, values=field_values, textvariable=field_var, state="readonly", width=24)
        field_combo.grid(row=0, column=1, sticky="w", pady=(0, 6))

        ttk.Label(frame, text="Eski Değer").grid(row=1, column=0, sticky="w", pady=(0, 6))
        old_var = tk.StringVar()
        old_entry = ttk.Entry(frame, textvariable=old_var, width=28)
        old_entry.grid(row=1, column=1, sticky="w", pady=(0, 6))

        ttk.Label(frame, text="Yeni Değer").grid(row=2, column=0, sticky="w", pady=(0, 6))
        new_var = tk.StringVar()
        new_entry = ttk.Entry(frame, textvariable=new_var, width=28)
        new_entry.grid(row=2, column=1, sticky="w", pady=(0, 6))

        use_filters_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            frame,
            text="Mevcut filtreleri kullan",
            variable=use_filters_var,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 6))

        info_var = tk.StringVar(value="Etkilenecek kayıt sayısını görmek için Kontrol Et'e tıkla.")
        ttk.Label(frame, textvariable=info_var, style="Muted.TLabel").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(2, 8)
        )

        def _selected_field_key():
            label = field_var.get()
            return next((f for l, f in field_labels if l == label), "marka")

        def _append_old_value_filter(where, params, field, old_val):
            if field == "birim" and not old_val:
                where.append(f"({field} IS NULL OR TRIM({field}) = '')")
            else:
                where.append(f"TRIM({field}) = ?")
                params.append(old_val)

        def _old_value_label(field, old_val):
            if field == "birim" and not old_val:
                return "boş"
            return old_val

        def _count_matches():
            field = _selected_field_key()
            old_val = old_var.get().strip()
            if not old_val and field != "birim":
                messagebox.showwarning("Uyarı", "Eski değer boş olamaz.", parent=dialog)
                return
            where, params = [], []
            if use_filters_var.get():
                where, params = self._build_filter_where()
            where = list(where)
            params = list(params)
            _append_old_value_filter(where, params, field, old_val)

            sql = "SELECT COUNT(*) AS total FROM bilgisayar"
            if where:
                sql += " WHERE " + " AND ".join(where)
            row = self.conn.execute(sql, tuple(params)).fetchone()
            count = int(row["total"]) if row else 0
            info_var.set(f"Eşleşen kayıt: {count}")

        def _apply():
            field = _selected_field_key()
            old_val = old_var.get().strip()
            new_val = new_var.get().strip()
            if not old_val and field != "birim":
                messagebox.showwarning("Uyarı", "Eski değer boş olamaz.", parent=dialog)
                return
            if not new_val:
                messagebox.showwarning("Uyarı", "Yeni değer boş olamaz.", parent=dialog)
                return
            if field == "gelis_tarih":
                new_norm = self._normalize_date(new_val)
                if new_norm is None:
                    messagebox.showwarning("Uyarı", "Geliş Tarihi YYYY-AA-GG formatında olmalı.", parent=dialog)
                    return
                new_val = new_norm
            if old_val == new_val:
                messagebox.showinfo("Bilgi", "Eski ve yeni değer ayni. Degisiklik yapilmadi.", parent=dialog)
                return

            where, params = [], []
            if use_filters_var.get():
                where, params = self._build_filter_where()
            _append_old_value_filter(where, params, field, old_val)

            sql = "SELECT COUNT(*) AS total FROM bilgisayar"
            if where:
                sql += " WHERE " + " AND ".join(where)
            row = self.conn.execute(sql, tuple(params)).fetchone()
            count = int(row["total"]) if row else 0
            if count == 0:
                messagebox.showwarning("Uyarı", "Eşleşen kayıt bulunamadı.", parent=dialog)
                return

            field_label = label_by_field.get(field, field)
            old_display = _old_value_label(field, old_val)
            if not messagebox.askyesno(
                "Onay",
                f"{count} kayıt için {field_label} '{old_display}' -> '{new_val}' olarak güncellensin mi?",
                parent=dialog,
            ):
                return

            ts = now_iso()
            update_sql = f"UPDATE bilgisayar SET {field} = ?, updated_at = ?"
            if where:
                update_sql += " WHERE " + " AND ".join(where)
            self.conn.execute(update_sql, (new_val, ts, *params))
            self.conn.commit()
            self._refresh_data()
            write_log(
                self.current_user["username"],
                "ASSET_BULK_UPDATE",
                "OK",
                f"field={field}; from={old_display}; to={new_val}; count={count}",
            )
            messagebox.showinfo("Bilgi", f"{count} kayıt güncellendi.", parent=dialog)
            dialog.destroy()

        btn_row = ttk.Frame(frame)
        btn_row.grid(row=5, column=0, columnspan=2, sticky="e")
        ttk.Button(btn_row, text="Kontrol Et", command=_count_matches, style="Soft.TButton", width=12).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(btn_row, text="Uygula", command=_apply, style="Primary.TButton", width=10).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(btn_row, text="Vazgeç", command=dialog.destroy, width=10).pack(side="left")

        old_entry.focus_set()

    def _export_zimmet_form_excel(self, data, ts_value):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
            from openpyxl.worksheet.page import PageMargins
        except ImportError:
            messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
            return

        path = filedialog.asksaveasfilename(
            title="Zimmet Formu Kaydet",
            defaultextension=".xlsx",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            messagebox.showwarning("Uyarı", "Kaydetme iptal edildi.")
            return

        teslim_alan_ad = (data.get("kullanici") or "").strip()
        teslim_eden_ad = self._current_user_display_name()

        wb = Workbook()
        ws = wb.active
        ws.title = "Zimmet Formu"

        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.orientation = ws.ORIENTATION_PORTRAIT
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.35, bottom=0.35)
        ws.sheet_view.showGridLines = False

        title_font = Font(bold=True, size=14)
        header_fill = PatternFill("solid", fgColor="D9D9D9")
        thin = Side(style="thin", color="000000")
        border = Border(top=thin, left=thin, right=thin, bottom=thin)
        line_border = Border(bottom=thin)

        def apply_border(row_start, col_start, row_end, col_end, cell_border=border):
            for r in range(row_start, row_end + 1):
                for c in range(col_start, col_end + 1):
                    ws.cell(row=r, column=c).border = cell_border

        # Logo (sol üst) ve kurum adı
        ws.merge_cells("A1:A3")
        ws.row_dimensions[1].height = 22
        ws.row_dimensions[2].height = 20
        ws.row_dimensions[3].height = 22
        logo_error = None
        logo_path = None
        logo_candidates = [
            APP_DIR / LOGO_FILENAME,
            APP_DIR / LOGO_FILENAME.upper(),
            APP_DIR / LOGO_FILENAME.replace(".jpg", ".JPG"),
            APP_DIR / LOGO_FILENAME.replace(".jpg", ".png"),
            APP_DIR / LOGO_FILENAME.replace(".jpg", ".PNG"),
            BASE_DIR / LOGO_FILENAME,
            BASE_DIR / LOGO_FILENAME.upper(),
            BASE_DIR / LOGO_FILENAME.replace(".jpg", ".JPG"),
            BASE_DIR / LOGO_FILENAME.replace(".jpg", ".png"),
            BASE_DIR / LOGO_FILENAME.replace(".jpg", ".PNG"),
            Path.cwd() / LOGO_FILENAME,
            Path.cwd() / LOGO_FILENAME.upper(),
            Path.cwd() / LOGO_FILENAME.replace(".jpg", ".JPG"),
            Path.cwd() / LOGO_FILENAME.replace(".jpg", ".png"),
            Path.cwd() / LOGO_FILENAME.replace(".jpg", ".PNG"),
        ]
        logo_path = next((p for p in logo_candidates if p.exists()), None)
        if logo_path:
            try:
                from PIL import Image as PILImage  # Pillow gerekli
                _ = PILImage.open(str(logo_path))
                from openpyxl.drawing.image import Image as XLImage
                img = XLImage(str(logo_path))
                max_w, max_h = 85, 52
                if img.width and img.height:
                    scale = min(max_w / img.width, max_h / img.height, 1.0)
                    img.width = int(img.width * scale)
                    img.height = int(img.height * scale)
                img.anchor = "A1"
                ws.add_image(img)
            except Exception as exc:
                logo_error = f"{exc} (Python: {sys.executable})"
        else:
            logo_error = f"Logo bulunamadı: {LOGO_FILENAME} (aranan klasör: {BASE_DIR})"

        ws.merge_cells("B1:F1")
        ws["B1"] = "TÜRKİYE İSTATİSTİK KURUMU DENİZLİ BÖLGE MÜDÜRLÜĞÜ"
        ws["B1"].font = Font(bold=True, size=14)
        ws["B1"].alignment = Alignment(horizontal="center", vertical="center")

        ws.merge_cells("B3:F3")
        ws["B3"] = "ZİMMET TESLİM TUTANAĞI"
        ws["B3"].font = title_font
        ws["B3"].alignment = Alignment(horizontal="center", vertical="center")

        info_rows = [
            ("Tarih", ts_value),
            ("Teslim Alan", teslim_alan_ad),
            ("Teslim Alan (TCKN)", data.get("tckn", "")),
            ("Birim", data.get("birim", "")),
            ("Teslim Eden", teslim_eden_ad),
        ]
        row_idx = 5
        for label, value in info_rows:
            ws.merge_cells(start_row=row_idx, start_column=2, end_row=row_idx, end_column=6)
            ws[f"A{row_idx}"] = label
            ws[f"B{row_idx}"] = value
            ws[f"A{row_idx}"].font = Font(bold=True)
            ws[f"A{row_idx}"].alignment = Alignment(horizontal="left", vertical="center")
            ws[f"B{row_idx}"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            ws.row_dimensions[row_idx].height = 18
            apply_border(row_idx, 1, row_idx, 6)
            row_idx += 1

        row_idx += 1
        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=6)
        decl_cell = ws.cell(
            row=row_idx,
            column=1,
            value=(
                "Aşağıda adı geçen donatıları sağlam, çalışır vaziyette teslim aldım. "
                "İşim ile ilgili verilen bu donatıların bakım ve muhafazasından sorumlu olduğumu biliyorum. "
                "Ayrıca, ilgili donatıları doğru ve uygun şekilde kullanacağımı, donatıların idarece geri "
                "istenmesi, donatının bozulması veya hasar görmesi halinde ilgili donatıyı tüm parçaları ile "
                "birim yetkilisine ve/veya bilişim sorumlusuna teslim edeceğimi beyan ve taahhüt ediyorum."
            ),
        )
        decl_cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        apply_border(row_idx, 1, row_idx, 6)
        ws.row_dimensions[row_idx].height = 62
        row_idx += 1

        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=6)
        ws.cell(row=row_idx, column=1, value="Zimmetlenen Cihaz Bilgileri").font = Font(bold=True)
        ws.cell(row=row_idx, column=1).alignment = Alignment(horizontal="left", vertical="center")
        apply_border(row_idx, 1, row_idx, 6)
        row_idx += 1

        headers = [
            ("Sicil No", 1, 1),
            ("Seri No", 2, 2),
            ("Tür", 3, 3),
            ("Marka", 4, 4),
            ("Model", 5, 6),
        ]
        for h, start_col, end_col in headers:
            if start_col != end_col:
                ws.merge_cells(start_row=row_idx, start_column=start_col, end_row=row_idx, end_column=end_col)
            cell = ws.cell(row=row_idx, column=start_col, value=h)
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            apply_border(row_idx, start_col, row_idx, end_col)
        ws.row_dimensions[row_idx].height = 20
        row_idx += 1

        values = [
            (data.get("sicil_no", ""), 1, 1),
            (data.get("seri_no", ""), 2, 2),
            (data.get("tur", ""), 3, 3),
            (data.get("marka", ""), 4, 4),
            (data.get("model", ""), 5, 6),
        ]
        for v, start_col, end_col in values:
            if start_col != end_col:
                ws.merge_cells(start_row=row_idx, start_column=start_col, end_row=row_idx, end_column=end_col)
            cell = ws.cell(row=row_idx, column=start_col, value=v)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True, shrink_to_fit=True)
            apply_border(row_idx, start_col, row_idx, end_col)
        ws.row_dimensions[row_idx].height = 24
        row_idx += 2

        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=6)
        note_cell = ws.cell(row=row_idx, column=1, value="Notlar")
        note_cell.font = Font(bold=True)
        note_cell.alignment = Alignment(horizontal="left", vertical="center")
        apply_border(row_idx, 1, row_idx, 6)
        row_idx += 1

        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx + 3, end_column=6)
        note_value_cell = ws.cell(row=row_idx, column=1, value=data.get("notlar", ""))
        note_value_cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        for note_row in range(row_idx, row_idx + 4):
            ws.row_dimensions[note_row].height = 24
        apply_border(row_idx, 1, row_idx + 3, 6)
        row_idx += 4

        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=3)
        ws.merge_cells(start_row=row_idx, start_column=4, end_row=row_idx, end_column=6)
        ws.cell(row=row_idx, column=1, value="Teslim Eden Bilgileri").font = Font(bold=True)
        ws.cell(row=row_idx, column=4, value="Teslim Alan Bilgileri").font = Font(bold=True)
        ws.cell(row=row_idx, column=1).alignment = Alignment(horizontal="left", vertical="center")
        ws.cell(row=row_idx, column=4).alignment = Alignment(horizontal="left", vertical="center")
        apply_border(row_idx, 1, row_idx, 6)
        row_idx += 1

        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=3)
        ws.merge_cells(start_row=row_idx, start_column=4, end_row=row_idx, end_column=6)
        ws.cell(row=row_idx, column=1, value=teslim_eden_ad)
        ws.cell(row=row_idx, column=4, value=teslim_alan_ad)
        ws.row_dimensions[row_idx].height = 28
        ws.cell(row=row_idx, column=1).alignment = Alignment(
            horizontal="left",
            vertical="center",
            wrap_text=True,
            shrink_to_fit=True,
        )
        ws.cell(row=row_idx, column=4).alignment = Alignment(
            horizontal="left",
            vertical="center",
            wrap_text=True,
            shrink_to_fit=True,
        )
        ws.cell(row=row_idx, column=1).font = Font(size=11)
        ws.cell(row=row_idx, column=4).font = Font(size=11)
        apply_border(row_idx, 1, row_idx, 6)
        row_idx += 1

        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=3)
        ws.merge_cells(start_row=row_idx, start_column=4, end_row=row_idx, end_column=6)
        ws.cell(row=row_idx, column=1, value="İmza:")
        ws.cell(row=row_idx, column=4, value="İmza:")
        ws.row_dimensions[row_idx].height = 52
        ws.cell(row=row_idx, column=1).alignment = Alignment(horizontal="left", vertical="top")
        ws.cell(row=row_idx, column=4).alignment = Alignment(horizontal="left", vertical="top")
        apply_border(row_idx, 1, row_idx, 6)
        ws.print_area = f"A1:F{row_idx}"

        ws.column_dimensions["A"].width = 20
        ws.column_dimensions["B"].width = 18
        ws.column_dimensions["C"].width = 16
        ws.column_dimensions["D"].width = 18
        ws.column_dimensions["E"].width = 14
        ws.column_dimensions["F"].width = 14

        write_log(self.current_user["username"], "EXPORT_ZIMMET_FORM_XLSX", "INFO", f"save_path={path}")
        if logo_error:
            write_log(self.current_user["username"], "EXPORT_ZIMMET_FORM_XLSX", "WARN", f"logo_error={logo_error}")
        try:
            wb.save(path)
        except OSError:
            messagebox.showerror("Hata", "Dosya kaydedilemedi. Dosya açik olabilir.")
            return
        except Exception as exc:
            messagebox.showerror("Hata", f"Dosya kaydedilemedi:\n{exc}")
            return

        if not Path(path).exists():
            messagebox.showerror("Hata", "Dosya kaydedilemedi. Yetki veya yol problemi olabilir.")
            return

        write_log(self.current_user["username"], "EXPORT_ZIMMET_FORM_XLSX", "OK", f"path={path}")
        if logo_error:
            messagebox.showwarning("Uyarı", f"Logo eklenemedi:\n{logo_error}")
        messagebox.showinfo("Bilgi", f"Zimmet formu kaydedildi:\n{path}")

    def _export_servis_form_excel(self, data, ts_value):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
            from openpyxl.worksheet.page import PageMargins
        except ImportError:
            messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
            return

        path = filedialog.asksaveasfilename(
            title="Servis Formu Kaydet",
            defaultextension=".xlsx",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            messagebox.showwarning("Uyarı", "Kaydetme iptal edildi.")
            return

        teslim_eden = self._lookup_user_profile(data.get("kullanici", ""), data.get("tckn", ""))
        teslim_alan = self._lookup_user_profile(self.current_user.get("username", ""), "")
        teslim_eden_ad = teslim_eden.get("ad") or (data.get("kullanici") or "").strip()
        teslim_alan_ad = teslim_alan.get("ad") or self._current_user_display_name()
        teslim_tarihi = self._format_display_date(ts_value)

        wb = Workbook()
        ws = wb.active
        ws.title = "Servis Kabul Formu"
        ws.sheet_view.showGridLines = True
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.25, bottom=0.25)

        thin = Side(style="thin", color="000000")
        medium = Side(style="medium", color="000000")
        border = Border(top=thin, left=thin, right=thin, bottom=thin)
        outer_border = Border(top=medium, left=medium, right=medium, bottom=medium)
        header_fill = PatternFill("solid", fgColor="F2F2F2")

        def border_range(row_start, col_start, row_end, col_end, cell_border=border):
            for r in range(row_start, row_end + 1):
                for c in range(col_start, col_end + 1):
                    ws.cell(r, c).border = cell_border

        for col, width in {
            "A": 13, "B": 13, "C": 13, "D": 18, "E": 18, "F": 18,
            "G": 18, "H": 18, "I": 8, "J": 8, "K": 8, "L": 12, "M": 12, "N": 14,
        }.items():
            ws.column_dimensions[col].width = width

        for row in range(1, 37):
            ws.row_dimensions[row].height = 20

        logo_error = None
        logo_candidates = [
            APP_DIR / LOGO_FILENAME,
            APP_DIR / LOGO_FILENAME.upper(),
            APP_DIR / LOGO_FILENAME.replace(".jpg", ".JPG"),
            APP_DIR / LOGO_FILENAME.replace(".jpg", ".png"),
            APP_DIR / LOGO_FILENAME.replace(".jpg", ".PNG"),
            BASE_DIR / LOGO_FILENAME,
            BASE_DIR / LOGO_FILENAME.upper(),
            BASE_DIR / LOGO_FILENAME.replace(".jpg", ".JPG"),
            BASE_DIR / LOGO_FILENAME.replace(".jpg", ".png"),
            BASE_DIR / LOGO_FILENAME.replace(".jpg", ".PNG"),
            Path.cwd() / LOGO_FILENAME,
            Path.cwd() / LOGO_FILENAME.upper(),
            Path.cwd() / LOGO_FILENAME.replace(".jpg", ".JPG"),
            Path.cwd() / LOGO_FILENAME.replace(".jpg", ".png"),
            Path.cwd() / LOGO_FILENAME.replace(".jpg", ".PNG"),
        ]
        logo_path = next((p for p in logo_candidates if p.exists()), None)
        if logo_path:
            try:
                from PIL import Image as PILImage
                _ = PILImage.open(str(logo_path))
                from openpyxl.drawing.image import Image as XLImage
                img = XLImage(str(logo_path))
                max_w, max_h = 135, 70
                if img.width and img.height:
                    scale = min(max_w / img.width, max_h / img.height, 1.0)
                    img.width = int(img.width * scale)
                    img.height = int(img.height * scale)
                img.anchor = "A1"
                ws.add_image(img)
            except Exception as exc:
                logo_error = f"{exc} (Python: {sys.executable})"
        else:
            logo_error = f"Logo bulunamadı: {LOGO_FILENAME} (aranan klasör: {BASE_DIR})"

        ws.merge_cells("A1:B4")
        ws.merge_cells("C1:J4")
        ws["C1"] = "Denizli Bölge Müdürlüğü Bilgi İşlem ve İletişim Takımı\nServis Kabul Formu"
        ws["C1"].font = Font(bold=True, size=14)
        ws["C1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.merge_cells("K1:L2")
        ws["K1"] = "TUTANAK"
        ws["K1"].font = Font(bold=True, color="9C0006")
        ws["K1"].alignment = Alignment(horizontal="center", vertical="center")
        ws["K1"].fill = header_fill
        border_range(1, 1, 4, 14, outer_border)

        table_header_row = 6
        table_value_row = 7
        table_bottom_row = 12
        table_columns = [
            ("Cinsi", 1, 1),
            ("Marka", 2, 2),
            ("Model", 3, 3),
            ("Seri No", 4, 4),
            ("Durumu", 5, 6),
            ("Açıklama", 7, 14),
        ]
        for title, start_col, end_col in table_columns:
            if start_col != end_col:
                ws.merge_cells(start_row=table_header_row, start_column=start_col, end_row=table_header_row, end_column=end_col)
            cell = ws.cell(table_header_row, start_col, title)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.fill = header_fill
            border_range(table_header_row, start_col, table_header_row, end_col)

        row_values = [
            (data.get("tur", ""), 1, 1),
            (data.get("marka", ""), 2, 2),
            (data.get("model", ""), 3, 3),
            (data.get("seri_no", ""), 4, 4),
            (data.get("durum", ""), 5, 6),
            (data.get("notlar", ""), 7, 14),
        ]
        for value, start_col, end_col in row_values:
            ws.merge_cells(start_row=table_value_row, start_column=start_col, end_row=table_bottom_row, end_column=end_col)
            cell = ws.cell(table_value_row, start_col, value)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True, shrink_to_fit=True)
            border_range(table_value_row, start_col, table_bottom_row, end_col)
        for r in range(table_value_row, table_bottom_row + 1):
            ws.row_dimensions[r].height = 28

        note_row = 13
        ws.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=14)
        ws.cell(note_row, 1, "Not:")
        ws.cell(note_row, 1).font = Font(bold=True, underline="single")
        ws.cell(note_row, 1).alignment = Alignment(horizontal="left", vertical="center")
        border_range(note_row, 1, note_row + 10, 14, Border())

        left_col = 2
        right_col = 11
        info_start = 25
        ws.cell(info_start, left_col, "Teslim Eden").font = Font(bold=True, underline="single")
        ws.cell(info_start, right_col, "Teslim Alan").font = Font(bold=True, underline="single")

        left_info = [
            ("Ad Soyad:", teslim_eden_ad),
            ("Ünvanı:", teslim_eden.get("gorev", "")),
            ("Sicil No:", teslim_eden.get("tckn", "")),
            ("Teslim Tarihi:", teslim_tarihi),
            ("İmza:", ""),
        ]
        right_info = [
            ("Ad Soyad:", teslim_alan_ad),
            ("Ünvanı:", teslim_alan.get("gorev", "")),
            ("Sicil No:", teslim_alan.get("tckn", "")),
            ("Teslim Tarihi:", teslim_tarihi),
            ("İmza:", ""),
        ]
        for offset, (label, value) in enumerate(left_info, start=1):
            r = info_start + offset
            ws.cell(r, left_col - 1, label).font = Font(bold=True)
            ws.cell(r, left_col - 1).alignment = Alignment(horizontal="right")
            ws.cell(r, left_col, value).alignment = Alignment(horizontal="left")
        for offset, (label, value) in enumerate(right_info, start=1):
            r = info_start + offset
            ws.cell(r, right_col - 1, label).font = Font(bold=True)
            ws.cell(r, right_col - 1).alignment = Alignment(horizontal="right")
            ws.cell(r, right_col, value).alignment = Alignment(horizontal="left")

        footnotes = [
            "* Garantisi devam eden tüm cihazların servisi, Garanti Kapsamındaki firma tarafından sağlanır.",
            "Garanti servisinde oluşabilecek garanti dışı servis, tamir, bakım, parça değişimi ve kargo ücretlerinin tamamı Zimmet Sahibine Aittir.",
            "* Garantisi biten cihazlarda yapılan servis, bakım, tamir, yedek parça, parça değişimi, vb. tüm giderler Zimmet Sahibince karşılanacaktır.",
            "* Teslim edilen cihazda oluşan ve oluşabilecek her türlü arıza Zimmet Sahibine aittir.",
        ]
        for idx, text in enumerate(footnotes, start=34):
            ws.merge_cells(start_row=idx, start_column=1, end_row=idx, end_column=14)
            ws.cell(idx, 1, text)
            ws.cell(idx, 1).alignment = Alignment(horizontal="left", vertical="center")

        ws.print_area = "A1:N37"

        write_log(self.current_user["username"], "EXPORT_SERVIS_FORM_XLSX", "INFO", f"save_path={path}")
        if logo_error:
            write_log(self.current_user["username"], "EXPORT_SERVIS_FORM_XLSX", "WARN", f"logo_error={logo_error}")
        try:
            wb.save(path)
        except OSError:
            messagebox.showerror("Hata", "Dosya kaydedilemedi. Dosya açik olabilir.")
            return
        except Exception as exc:
            messagebox.showerror("Hata", f"Dosya kaydedilemedi:\n{exc}")
            return

        if not Path(path).exists():
            messagebox.showerror("Hata", "Dosya kaydedilemedi. Yetki veya yol problemi olabilir.")
            return

        write_log(self.current_user["username"], "EXPORT_SERVIS_FORM_XLSX", "OK", f"path={path}")
        if logo_error:
            messagebox.showwarning("Uyarı", f"Logo eklenemedi:\n{logo_error}")
        messagebox.showinfo("Bilgi", f"Servis formu kaydedildi:\n{path}")

    def _current_user_display_name(self):
        username = (self.current_user.get("username") or "").strip()
        current_name = (self.current_user.get("kullanici_ad") or "").strip()
        if current_name:
            return current_name
        if not username:
            return ""

        try:
            row = self.conn.execute(
                """
                SELECT kullanici_ad
                FROM users
                WHERE LOWER(TRIM(username)) = LOWER(TRIM(?))
                LIMIT 1
                """,
                (username,),
            ).fetchone()
        except sqlite3.Error:
            row = None

        if row and row["kullanici_ad"]:
            return str(row["kullanici_ad"]).strip()
        return username

    def _lookup_user_profile(self, person_text: str, tckn_text: str = ""):
        query = (person_text or "").strip()
        tckn = (tckn_text or "").strip()
        empty = {"ad": query, "gorev": "", "tckn": tckn}

        try:
            row = None
            if tckn:
                row = self.conn.execute(
                    """
                    SELECT username, kullanici_ad, gorev, tckn
                    FROM users
                    WHERE TRIM(tckn) = TRIM(?)
                    LIMIT 1
                    """,
                    (tckn,),
                ).fetchone()
            if row is None and query:
                row = self.conn.execute(
                    """
                    SELECT username, kullanici_ad, gorev, tckn
                    FROM users
                    WHERE LOWER(TRIM(username)) = LOWER(TRIM(?))
                       OR LOWER(TRIM(kullanici_ad)) = LOWER(TRIM(?))
                    LIMIT 1
                    """,
                    (query, query),
                ).fetchone()
        except sqlite3.Error:
            row = None

        if not row:
            return empty

        ad = (row["kullanici_ad"] or "").strip() or (row["username"] or "").strip() or query
        return {
            "ad": ad,
            "gorev": (row["gorev"] or "").strip(),
            "tckn": (row["tckn"] or "").strip() or tckn,
        }

    def _format_display_date(self, value: str):
        text = (value or "").strip()
        if not text:
            return datetime.now().strftime("%d.%m.%Y")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(text, fmt).strftime("%d.%m.%Y")
            except ValueError:
                continue
        return text

    def _base_query(self):
        return """
        SELECT id, kullanici, tckn, birim, sicil_no, tur, marka, model, seri_no, durum, gelis_tarih,
               islemci, bellek, hdd_kapasite, ssd_kapasite, olcu_birimi, fiyat,
               saglama_sekli, pc_adi, notlar, updated_at
        FROM bilgisayar
    """

    def _turkish_lower(self, value: str):
        if value is None:
            return ""
        text = str(value)
        text = text.replace("I", "ı").replace("İ", "i")
        return text.lower().strip()

    def _turkish_sort_key(self, value: str):
        text = self._turkish_lower(value)
        order = {ch: i for i, ch in enumerate(TURKISH_ALPHABET)}
        key = []
        for ch in text:
            if ch in order:
                key.append(order[ch])
            elif ch.isdigit():
                key.append(1000 + ord(ch))
            else:
                key.append(2000 + ord(ch))
        return key

    def _sort_rows(self, rows):
        return sorted(
            rows,
            key=lambda r: (
                1 if not self._turkish_lower(r["kullanici"]) else 0,
                self._turkish_sort_key(r["kullanici"]),
                1 if not self._turkish_lower(r["birim"]) else 0,
                self._turkish_sort_key(r["birim"]),
                1 if not self._turkish_lower(r["tur"]) else 0,
                self._turkish_sort_key(r["tur"]),
                1 if not self._turkish_lower(r["marka"]) else 0,
                self._turkish_sort_key(r["marka"]),
                1 if not self._turkish_lower(r["model"]) else 0,
                self._turkish_sort_key(r["model"]),
            ),
        )

    def _get_asset_search_blobs(self, row):
        row_id = row["id"]
        cached = self.asset_search_blob_cache.get(row_id)
        if cached:
            return cached

        search_text = " ".join(str(row[c] or "") for c in ASSET_SEARCH_FIELDS)
        raw_blob = search_text.casefold()
        normalized_blob = self._normalize_user_text(search_text)
        self.asset_search_blob_cache[row_id] = (raw_blob, normalized_blob)
        return raw_blob, normalized_blob

    def _apply_asset_search(self, rows, query: str):
        q = (query or "").strip()
        if not q or len(q) < ASSET_SEARCH_MIN_CHARS:
            return rows

        raw_query = q.casefold()
        normalized_query = self._normalize_user_text(q)
        use_normalized = bool(normalized_query and normalized_query != raw_query)

        filtered = []
        for row in rows:
            raw_blob, normalized_blob = self._get_asset_search_blobs(row)
            if raw_query in raw_blob:
                filtered.append(row)
                continue
            if use_normalized and normalized_query in normalized_blob:
                filtered.append(row)
        return filtered

    def _load_records(self):
        q = self.search_var.get().strip()
        dep = self.filter_birim_var.get().strip()
        dur = self.filter_durum_var.get().strip()
        tur = self.filter_tur_var.get().strip()
        marka = self.filter_marka_var.get().strip()
        model = self.filter_model_var.get().strip()

        where = []
        params = []

        self._append_birim_filter(where, params, dep)

        if dur and dur != ALL_STATUSES:
            where.append("durum = ?")
            params.append(dur)

        if tur and tur != ALL_TYPES:
            where.append("tur = ?")
            params.append(tur)

        if marka and marka != ALL_BRANDS:
            where.append("marka = ?")
            params.append(marka)

        if model and model != ALL_MODELS:
            where.append("model = ?")
            params.append(model)

        sql = self._base_query()
        if where:
            sql += " WHERE " + " AND ".join(where)
        rows = self.conn.execute(sql, tuple(params)).fetchall()
        rows = self._sort_rows(rows)
        rows = self._apply_asset_search(rows, q)
        self._fill_tree(rows, search_query=q)

    def _fill_tree(self, rows, search_query=""):
        for item in self.tree.get_children():
            self.tree.delete(item)

        durum_tag = {
            "AKTİF": "durum_aktif",
            "PASİF": "durum_pasif",
            "ARIZALI": "durum_arizali",
            "DEPO": "durum_depo",
            "SERVİSTE": "durum_serviste",
            "HURDA": "durum_hurda",
            "DEVİR": "durum_devir",
        }

        for i, r in enumerate(rows):
            zebra = "even" if i % 2 == 0 else "odd"
            dtag = durum_tag.get(r["durum"], "")
            values = tuple((r[c] if r[c] is not None else "") for c in self.columns)
            self.tree.insert("", "end", values=values, tags=(zebra, dtag))

        self._update_asset_summary(rows)

        devir_count = sum(
            1 for r in rows if (r["durum"] or "").strip().upper() == "DEVİR"
        )
        total_non_devir = max(0, len(rows) - devir_count)

        if search_query and len(search_query.strip()) < ASSET_SEARCH_MIN_CHARS:
            self.filter_count_var.set(
                f"Filtre Sonucu: {total_non_devir} | Arama için en az {ASSET_SEARCH_MIN_CHARS} karakter girin"
            )
        else:
            self.filter_count_var.set(f"Filtre Sonucu: {total_non_devir}")
        self.status_var.set(
            f"Kullanıcı: {self.current_user['username']} ({self.current_user['role']}) | Toplam {len(rows)} kayıt listelendi."
        )

    def _update_asset_summary(self, rows):
        status_counts = {status: 0 for status in STATUS_VALUES}
        type_counts = {item: 0 for item in BILGISAYAR_TURU_VALUES}
        normalized_type_map = {self._normalize_user_text(item): item for item in BILGISAYAR_TURU_VALUES}
        user_keys = set()

        for row in rows:
            status = (row["durum"] or "").strip().upper()
            if status in status_counts:
                status_counts[status] += 1
            if status == "DEVİR":
                continue
            tur_text = self._normalize_user_text(row["tur"] or "")
            tur_key = normalized_type_map.get(tur_text)
            if tur_key:
                type_counts[tur_key] += 1
            user_name = (row["kullanici"] or "").strip()
            if user_name:
                user_keys.add(self._normalize_user_text(user_name))

        total_rows = len(rows)
        devir_count = status_counts.get("DEVİR", 0)
        total_non_devir = max(0, total_rows - devir_count)
        self.asset_total_var.set(f"Durum Toplam: {total_non_devir}")
        self.asset_aktif_var.set(f"Aktif: {status_counts.get('AKTİF', 0)}")
        self.asset_arizali_var.set(f"Arızalı: {status_counts.get('ARIZALI', 0)}")
        self.asset_pasif_var.set(f"Pasif: {status_counts.get('PASİF', 0)}")
        self.asset_depo_var.set(f"Depo: {status_counts.get('DEPO', 0)}")
        self.asset_serviste_var.set(f"Serviste: {status_counts.get('SERVİSTE', 0)}")
        self.asset_hurda_var.set(f"Hurda: {status_counts.get('HURDA', 0)}")
        self.asset_devir_var.set(f"Devir: {devir_count}")
        self.asset_user_var.set(f"Kullanıcı: {len(user_keys)}")
        self.type_total_var.set(f"Tur Toplam: {total_non_devir}")
        self.type_masaustu_var.set(f"Masaüstü: {type_counts.get('MASAÜSTÜ', 0)}")
        self.type_dizustu_var.set(f"Dizüstü: {type_counts.get('DİZÜSTÜ', 0)}")
        self.type_tablet_var.set(f"Tablet: {type_counts.get('TABLET', 0)}")
        self.type_monitor_var.set(f"Monitör: {type_counts.get('MONİTOR', 0)}")
        self.type_kulaklik_var.set(f"Kulaklık: {type_counts.get('KULAKLIK', 0)}")

    def _load_filter_options(self):
        deps = self._get_distinct_filter_values("birim", ALL_DEPARTMENTS, exclude="birim")
        self.filter_birim["values"] = deps
        if self.filter_birim_var.get() not in deps:
            self.filter_birim_var.set(ALL_DEPARTMENTS)

        durumlar = self._get_distinct_filter_values("durum", ALL_STATUSES, exclude="durum")
        self.filter_durum["values"] = durumlar
        if self.filter_durum_var.get() not in durumlar:
            self.filter_durum_var.set(ALL_STATUSES)

        turler = self._get_distinct_filter_values("tur", ALL_TYPES, exclude="tur")
        self.filter_tur["values"] = turler
        if self.filter_tur_var.get() not in turler:
            self.filter_tur_var.set(ALL_TYPES)

        markalar = self._get_distinct_filter_values("marka", ALL_BRANDS, exclude="marka")
        self.filter_marka["values"] = markalar
        if self.filter_marka_var.get() not in markalar:
            self.filter_marka_var.set(ALL_BRANDS)

        modeller = self._get_distinct_filter_values("model", ALL_MODELS, exclude="model")
        self.filter_model["values"] = modeller
        if self.filter_model_var.get() not in modeller:
            self.filter_model_var.set(ALL_MODELS)

    def _append_birim_filter(self, where, params, dep):
        dep = (dep or "").strip()
        if not dep or dep == ALL_DEPARTMENTS:
            return
        if dep == NO_DEPARTMENT:
            where.append("(birim IS NULL OR TRIM(birim) = '')")
            return
        where.append("TRIM(birim) = ?")
        params.append(dep)

    def _build_filter_where(self, exclude=None):
        q = self.search_var.get().strip()
        dep = self.filter_birim_var.get().strip()
        dur = self.filter_durum_var.get().strip()
        tur = self.filter_tur_var.get().strip()
        marka = self.filter_marka_var.get().strip()
        model = self.filter_model_var.get().strip()

        where = []
        params = []

        if q and len(q) >= ASSET_SEARCH_MIN_CHARS:
            like_q = f"%{q}%"
            search_cols = [
                "sicil_no", "tur", "seri_no", "marka", "model", "durum",
                "islemci", "bellek", "hdd_kapasite", "ssd_kapasite", "olcu_birimi", "fiyat",
                "saglama_sekli", "pc_adi", "birim", "kullanici", "tckn",
            ]
            where.append("(" + " OR ".join([f"{c} LIKE ?" for c in search_cols]) + ")")
            params.extend([like_q] * len(search_cols))

        if exclude != "birim":
            self._append_birim_filter(where, params, dep)

        if exclude != "durum" and dur and dur != ALL_STATUSES:
            where.append("TRIM(durum) = ?")
            params.append(dur.strip())

        if exclude != "tur" and tur and tur != ALL_TYPES:
            where.append("TRIM(tur) = ?")
            params.append(tur.strip())

        if exclude != "marka" and marka and marka != ALL_BRANDS:
            where.append("TRIM(marka) = ?")
            params.append(marka.strip())

        if exclude != "model" and model and model != ALL_MODELS:
            where.append("TRIM(model) = ?")
            params.append(model.strip())

        return where, params

    def _get_distinct_filter_values(self, column, all_label, exclude=None):
        base_sql = (
            f"SELECT DISTINCT TRIM({column}) AS val "
            f"FROM bilgisayar "
            f"WHERE {column} IS NOT NULL AND TRIM({column}) <> ''"
        )
        where, params = self._build_filter_where(exclude=exclude)
        if where:
            base_sql += " AND " + " AND ".join(where)
        base_sql += " ORDER BY val"
        rows = self.conn.execute(base_sql, tuple(params)).fetchall()
        values = [all_label]
        values.extend(r["val"] for r in rows)
        if column == "birim":
            blank_sql = "SELECT 1 FROM bilgisayar WHERE (birim IS NULL OR TRIM(birim) = '')"
            if where:
                blank_sql += " AND " + " AND ".join(where)
            if self.conn.execute(blank_sql, tuple(params)).fetchone():
                values.append(NO_DEPARTMENT)
        return values

    def _get_row_value(self, row, key: str):
        if row is None:
            return ""
        if isinstance(row, (list, tuple)):
            idx_map = getattr(self, "_col_index_map", None)
            if idx_map is None and hasattr(self, "columns"):
                idx_map = {name: idx for idx, name in enumerate(self.columns)}
            if not idx_map or key not in idx_map:
                return ""
            idx = idx_map[key]
            return row[idx] if idx < len(row) else ""
        try:
            return row[key]
        except Exception:
            return ""

    def _style_total_row(self, tree):
        try:
            tree.tag_configure("total_row", font=("Segoe UI Semibold", 10), foreground="#111827")
        except tk.TclError:
            pass

    def _autosize_worksheet(self, ws, max_width: int = 45):
        for col_cells in ws.columns:
            length = max(len(str(cell.value or "")) for cell in col_cells)
            ws.column_dimensions[col_cells[0].column_letter].width = min(max_width, max(10, length + 2))

    def _bold_row(self, ws, row_idx: int):
        try:
            from openpyxl.styles import Font
        except ImportError:
            return
        for cell in ws[row_idx]:
            cell.font = Font(bold=True)

    def _exclude_devir_rows(self, rows):
        if not rows:
            return []
        filtered = []
        for row in rows:
            durum_val = self._get_row_value(row, "durum")
            durum_norm = (durum_val or "").strip().upper()
            if durum_norm == "DEVİR":
                continue
            filtered.append(row)
        return filtered

    def clear_filters(self):
        self.search_var.set("")
        self.filter_birim_var.set(ALL_DEPARTMENTS)
        self.filter_durum_var.set(ALL_STATUSES)
        self.filter_tur_var.set(ALL_TYPES)
        self.filter_marka_var.set(ALL_BRANDS)
        self.filter_model_var.set(ALL_MODELS)
        self._refresh_filters_and_records()

    def sort_by(self, col):
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        reverse = not self.sort_state.get(col, False)

        def key_func(pair):
            val = pair[0]
            if col == "id":
                try:
                    return int(val)
                except ValueError:
                    return -1
            return (val or "").lower()

        items.sort(key=key_func, reverse=reverse)
        for idx, (_, k) in enumerate(items):
            self.tree.move(k, "", idx)

        self.sort_state[col] = reverse

    def on_select(self, _event):
        selected = self.tree.selection()
        if not selected:
            return

        self._set_form_state(editable=True)
        values = self.tree.item(selected[0], "values")
        row_data = dict(zip(self.columns, values))
        self.selected_id = int(row_data["id"])

        for key in self.entries.keys():
            self._set_entry(key, row_data.get(key, ""))

        note_row = self.conn.execute(
            "SELECT notlar FROM bilgisayar WHERE id = ?", (self.selected_id,)
        ).fetchone()
        self._set_entry("notlar", note_row["notlar"] if note_row else "")
        self._sync_teslim_status_from_form()
        self._set_form_state(editable=False)

    def clear_form(self):
        self.selected_id = None
        self._set_form_state(editable=True)
        for key, entry in self.entries.items():
            if key == "durum":
                entry.set("AKTİF")
            elif key == "birim":
                entry.set("")
            elif key == "kullanici":
                entry.delete(0, tk.END)
            else:
                entry.delete(0, tk.END)
        self.teslimat_durum_var.set("")
        self.tree.selection_remove(self.tree.selection())
        self._set_form_state(editable=False)

    def _load_user_options(self):
        rows = self.conn.execute(
            """
            SELECT username, kullanici_ad
            FROM users
            ORDER BY username COLLATE NOCASE ASC
            """
        ).fetchall()
        values = [""]
        seen = set()
        for r in rows:
            username = (r["username"] or "").strip()
            display_name = (r["kullanici_ad"] or "").strip()
            primary = display_name or username
            if primary and primary not in seen:
                values.append(primary)
                seen.add(primary)
            if username and username not in seen:
                values.append(username)
                seen.add(username)
        self.user_all_values = values
        user_entry = self.entries.get("kullanici")
        if user_entry:
            current = user_entry.get().strip()
            if current and current not in values:
                user_entry.delete(0, tk.END)
                user_entry.insert(0, current)
            elif not current:
                user_entry.delete(0, tk.END)

    def _on_user_entry_key(self, _event):
        if self.suppress_user_suggest_until_key:
            self.suppress_user_suggest_until_key = False
        entry = self.entries.get("kullanici")
        if entry and not entry.get().strip():
            self._clear_user_related_fields(source="kullanici")
            self._hide_user_suggestions()
            return
        self._update_user_suggestions()

    def _on_user_entry_down(self, _event):
        if not self.user_listbox or not self.user_suggest_visible:
            self._show_user_suggestions()
        self._move_user_listbox_selection(1)
        if self.user_listbox:
            self.user_listbox.focus_set()
        return "break"

    def _on_user_entry_up(self, _event):
        if not self.user_listbox or not self.user_suggest_visible:
            self._show_user_suggestions()
        self._move_user_listbox_selection(-1)
        if self.user_listbox:
            self.user_listbox.focus_set()
        return "break"

    def _on_user_entry_enter(self, _event):
        entry = self.entries.get("kullanici")
        if entry and not entry.get().strip():
            self._hide_user_suggestions()
            self._focus_next_from_user_entry()
            return "break"
        if self.user_suggest_visible:
            self._accept_user_listbox_selection()
            self._focus_next_from_user_entry()
            return "break"
        if entry:
            matches = [v for v in self._get_filtered_user_values(entry.get()) if v]
            if matches:
                entry.delete(0, tk.END)
                entry.insert(0, matches[0])
                entry.icursor(tk.END)
                self._sync_user_details_from_user(force=True)
        self._focus_next_from_user_entry()
        return "break"

    def _on_user_entry_escape(self, _event):
        self._hide_user_suggestions()
        entry = self.entries.get("kullanici")
        if entry:
            entry.delete(0, tk.END)
            # Suppress both the text-trace update and the subsequent FocusIn show.
            self.suppress_user_suggest_count = 2
            self.suppress_user_suggest_until_key = True
            self._clear_user_related_fields(source="kullanici")
            entry.focus_set()
        return "break"

    def _on_global_escape(self, _event):
        if not self.user_suggest_visible:
            return None
        entry = self.entries.get("kullanici")
        self._hide_user_suggestions()
        if entry:
            entry.focus_set()
        return "break"

    def _on_user_entry_tab(self, _event):
        entry = self.entries.get("kullanici")
        if entry and not entry.get().strip():
            self._hide_user_suggestions()
            self._focus_next_from_user_entry()
            return "break"
        if self.user_suggest_visible:
            self._accept_user_listbox_selection()
            self._focus_next_from_user_entry()
            return "break"
        # If list is not visible but we have matches, accept first match.
        if entry:
            matches = [v for v in self._get_filtered_user_values(entry.get()) if v]
            if matches:
                entry.delete(0, tk.END)
                entry.insert(0, matches[0])
                entry.icursor(tk.END)
                self._sync_user_details_from_user(force=True)
                self._focus_next_from_user_entry()
                return "break"
        return None

    def _on_user_entry_shift_tab(self, _event):
        entry = self.entries.get("kullanici")
        if not entry:
            return "break"
        prev_widget = entry.tk_focusPrev()
        if prev_widget:
            prev_widget.focus_set()
        return "break"

    def _on_user_entry_ctrl_backspace(self, _event):
        entry = self.entries.get("kullanici")
        if not entry:
            return "break"
        text = entry.get()
        pos = entry.index(tk.INSERT)
        left = text[:pos]
        # Trim trailing spaces then remove last word segment
        left = left.rstrip()
        if not left:
            entry.delete(0, tk.END)
            return "break"
        new_left = left.rsplit(" ", 1)[0]
        new_text = new_left + text[pos:]
        entry.delete(0, tk.END)
        entry.insert(0, new_text)
        entry.icursor(len(new_left))
        self._update_user_suggestions()
        return "break"

    def _on_user_entry_focus_out(self, _event):
        self.root.after(100, self._maybe_hide_user_suggestions)
        entry = self.entries.get("kullanici")
        if entry and not entry.get().strip():
            self._clear_user_related_fields(source="kullanici")
            return
        self._sync_user_details_from_user()

    def _on_tckn_entry_key(self, _event):
        entry = self.entries.get("tckn")
        if not entry:
            return
        raw = entry.get().strip()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if not digits:
            self._clear_user_related_fields(source="tckn")
            return
        if len(digits) == 11:
            self._hide_user_suggestions()
            self._sync_user_from_tckn()

    def _on_tckn_entry_enter(self, _event):
        self._hide_user_suggestions()
        self._sync_user_from_tckn(force=True)
        self._on_entry_enter_next(_event)
        return "break"

    def _on_tckn_entry_focus_out(self, _event):
        entry = self.entries.get("tckn")
        if entry and not entry.get().strip():
            self._clear_user_related_fields(source="tckn")
            return
        self._hide_user_suggestions()
        self._sync_user_from_tckn()

    def _clear_user_related_fields(self, source: str):
        if source == "kullanici":
            tckn_entry = self.entries.get("tckn")
            if tckn_entry:
                tckn_entry.delete(0, tk.END)
            birim_entry = self.entries.get("birim")
            if birim_entry:
                if hasattr(birim_entry, "set"):
                    birim_entry.set("")
                else:
                    birim_entry.delete(0, tk.END)
            return

        if source == "tckn":
            user_entry = self.entries.get("kullanici")
            if user_entry:
                user_entry.delete(0, tk.END)
            birim_entry = self.entries.get("birim")
            if birim_entry:
                if hasattr(birim_entry, "set"):
                    birim_entry.set("")
                else:
                    birim_entry.delete(0, tk.END)
            return

    def _sync_user_from_tckn(self, force=False):
        tckn_entry = self.entries.get("tckn")
        if not tckn_entry:
            return

        raw = tckn_entry.get().strip()
        tckn_value = "".join(ch for ch in raw if ch.isdigit())
        if len(tckn_value) != 11:
            return

        matches = self._lookup_users_by_tckn(tckn_value)
        if not matches:
            return
        if len(matches) == 1:
            user_value, birim_value = self._extract_user_and_birim(matches[0])
        else:
            chosen = self._select_user_from_tckn_matches(matches, tckn_value)
            if not chosen:
                return
            user_value, birim_value = self._extract_user_and_birim(chosen)
        if not user_value and not birim_value:
            return

        user_entry = self.entries.get("kullanici")
        birim_entry = self.entries.get("birim")

        if user_entry and user_value:
            current_user = user_entry.get().strip()
            if not current_user or force:
                user_entry.delete(0, tk.END)
                user_entry.insert(0, user_value)
                user_entry.icursor(tk.END)

        if birim_entry and birim_value:
            current_birim = birim_entry.get().strip() if hasattr(birim_entry, "get") else ""
            if not current_birim or force:
                if hasattr(birim_entry, "set"):
                    birim_entry.set(birim_value)
                else:
                    birim_entry.delete(0, tk.END)
                    birim_entry.insert(0, birim_value)

    def _sync_user_details_from_user(self, force=False):
        self._sync_tckn_from_user(force=force)
        self._sync_birim_from_user(force=force)

    def _sync_tckn_from_user(self, force=False):
        user_entry = self.entries.get("kullanici")
        tckn_entry = self.entries.get("tckn")
        if not user_entry or not tckn_entry:
            return

        username = user_entry.get().strip()
        if not username:
            return

        tckn_value = self._lookup_user_tckn(username)
        if not tckn_value:
            return

        current_tckn = tckn_entry.get().strip()
        if current_tckn and not force:
            return

        tckn_entry.delete(0, tk.END)
        tckn_entry.insert(0, tckn_value)

    def _sync_birim_from_user(self, force=False):
        user_entry = self.entries.get("kullanici")
        birim_entry = self.entries.get("birim")
        if not user_entry or not birim_entry:
            return

        username = user_entry.get().strip()
        if not username:
            return

        birim_value = self._lookup_user_birim(username)
        if not birim_value:
            return

        current_birim = birim_entry.get().strip()
        if current_birim and not force:
            return

        if hasattr(birim_entry, "set"):
            birim_entry.set(birim_value)
        else:
            birim_entry.delete(0, tk.END)
            birim_entry.insert(0, birim_value)

    def _lookup_user_tckn(self, person_text: str):
        query = (person_text or "").strip()
        if not query:
            return ""

        row = self.conn.execute(
            """
            SELECT tckn
            FROM users
            WHERE tckn IS NOT NULL
              AND TRIM(tckn) <> ''
              AND (
                  LOWER(TRIM(username)) = LOWER(TRIM(?))
                  OR LOWER(TRIM(kullanici_ad)) = LOWER(TRIM(?))
              )
            LIMIT 1
            """,
            (query, query),
        ).fetchone()
        if row and row["tckn"]:
            return str(row["tckn"]).strip()

        norm_query = self._normalize_user_text(query)
        if not norm_query:
            return ""

        rows = self.conn.execute(
            """
            SELECT username, kullanici_ad, tckn
            FROM users
            WHERE tckn IS NOT NULL AND TRIM(tckn) <> ''
            """
        ).fetchall()
        for user_row in rows:
            if self._normalize_user_text(user_row["username"]) == norm_query:
                return str(user_row["tckn"]).strip()
            if self._normalize_user_text(user_row["kullanici_ad"]) == norm_query:
                return str(user_row["tckn"]).strip()

        return ""

    def _lookup_users_by_tckn(self, tckn_text: str):
        tckn = (tckn_text or "").strip()
        if not tckn:
            return []

        rows = self.conn.execute(
            """
            SELECT username, kullanici_ad, birim, tckn
            FROM users
            WHERE tckn IS NOT NULL
              AND TRIM(tckn) <> ''
              AND TRIM(tckn) = TRIM(?)
            ORDER BY username COLLATE NOCASE ASC
            """,
            (tckn,),
        ).fetchall()
        return list(rows) if rows else []

    def _extract_user_and_birim(self, row):
        user_value = (row["kullanici_ad"] or "").strip()
        if not user_value:
            user_value = (row["username"] or "").strip()
        birim_value = (row["birim"] or "").strip()
        return (user_value, birim_value)

    def _select_user_from_tckn_matches(self, matches, tckn_value: str):
        dialog = tk.Toplevel(self.root)
        dialog.title("TCKN Eşleşmeleri")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text=f"TCKN {tckn_value} için birden fazla kayıt bulundu. Lütfen seçin:",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 8))

        listbox = tk.Listbox(frame, height=min(8, max(3, len(matches))))
        listbox.pack(fill="both", expand=True)

        for row in matches:
            username = (row["username"] or "").strip()
            kullanici_ad = (row["kullanici_ad"] or "").strip()
            birim = (row["birim"] or "").strip()
            display_name = kullanici_ad or username or "-"
            label = f"{display_name}  |  {birim}" if birim else display_name
            listbox.insert(tk.END, label)

        if matches:
            listbox.selection_set(0)
            listbox.activate(0)

        chosen = {"row": None}

        def accept_selection(_event=None):
            sel = listbox.curselection()
            if not sel:
                return
            chosen["row"] = matches[sel[0]]
            dialog.destroy()

        def cancel_dialog(_event=None):
            dialog.destroy()

        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill="x", pady=(10, 0))
        ttk.Button(btn_frame, text="Seç", command=accept_selection, style="Primary.TButton").pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(btn_frame, text="İptal", command=cancel_dialog, style="Soft.TButton").pack(side="right")

        listbox.bind("<Return>", accept_selection)
        listbox.bind("<KP_Enter>", accept_selection)
        listbox.bind("<Escape>", cancel_dialog)
        dialog.bind("<Escape>", cancel_dialog)

        dialog.update_idletasks()
        w = dialog.winfo_reqwidth()
        h = dialog.winfo_reqheight()
        x = (dialog.winfo_screenwidth() - w) // 2
        y = (dialog.winfo_screenheight() - h) // 2
        dialog.geometry(f"{w}x{h}+{x}+{y}")

        dialog.wait_window()
        return chosen["row"]

    def _lookup_user_birim(self, person_text: str):
        query = (person_text or "").strip()
        if not query:
            return ""

        row = self.conn.execute(
            """
            SELECT birim
            FROM users
            WHERE birim IS NOT NULL
              AND TRIM(birim) <> ''
              AND (
                  LOWER(TRIM(username)) = LOWER(TRIM(?))
                  OR LOWER(TRIM(kullanici_ad)) = LOWER(TRIM(?))
              )
            LIMIT 1
            """,
            (query, query),
        ).fetchone()
        if row and row["birim"]:
            return str(row["birim"]).strip()

        norm_query = self._normalize_user_text(query)
        if not norm_query:
            return ""

        rows = self.conn.execute(
            """
            SELECT username, kullanici_ad, birim
            FROM users
            WHERE birim IS NOT NULL AND TRIM(birim) <> ''
            """
        ).fetchall()
        for user_row in rows:
            if self._normalize_user_text(user_row["username"]) == norm_query:
                return str(user_row["birim"]).strip()
            if self._normalize_user_text(user_row["kullanici_ad"]) == norm_query:
                return str(user_row["birim"]).strip()

        return ""

    def _maybe_hide_user_suggestions(self):
        if not self.user_suggest_win or not self.user_listbox:
            return
        focus = self.root.focus_get()
        if focus is self.user_listbox:
            return
        self._hide_user_suggestions()

    def _show_user_suggestions(self):
        if self.suppress_user_suggest_count > 0:
            self.suppress_user_suggest_count -= 1
            return
        if self.suppress_user_suggest_until_key:
            return
        entry = self.entries.get("kullanici")
        if not entry:
            return
        if not self.user_suggest_win:
            self.user_suggest_win = tk.Toplevel(self.root)
            self.user_suggest_win.overrideredirect(True)
            self.user_suggest_win.transient(self.root)

            frame = ttk.Frame(self.user_suggest_win)
            frame.pack(fill="both", expand=True)
            self.user_listbox = tk.Listbox(frame, height=6)
            self.user_listbox.pack(side="left", fill="both", expand=True)
            sb = ttk.Scrollbar(frame, orient="vertical", command=self.user_listbox.yview)
            sb.pack(side="right", fill="y")
            self.user_listbox.configure(yscrollcommand=sb.set)

            self.user_listbox.bind("<ButtonRelease-1>", self._on_user_listbox_select)
            self.user_listbox.bind("<Return>", self._on_user_listbox_select)
            self.user_listbox.bind("<Escape>", self._on_user_entry_escape, add="+")
            self.user_suggest_win.bind("<Escape>", self._on_user_entry_escape, add="+")
            self.user_listbox.bind("<Up>", lambda e: self._move_user_listbox_selection(-1) or "break")
            self.user_listbox.bind("<Down>", lambda e: self._move_user_listbox_selection(1) or "break")

        self._position_user_suggestions()
        self._update_user_suggestions()
        self.user_suggest_win.deiconify()
        self.user_suggest_visible = True

    def _position_user_suggestions(self):
        entry = self.entries.get("kullanici")
        if not entry or not self.user_suggest_win:
            return
        x = entry.winfo_rootx()
        w = entry.winfo_width()
        h = self._user_listbox_height_px()
        y_below = entry.winfo_rooty() + entry.winfo_height()
        y_above = entry.winfo_rooty() - h
        screen_h = entry.winfo_screenheight()
        if y_below + h <= screen_h:
            y = y_below
        else:
            y = max(0, y_above)
        self.user_suggest_win.geometry(f"{w}x{h}+{x}+{y}")

    def _hide_user_suggestions(self):
        if self.user_suggest_win:
            self.user_suggest_win.withdraw()
            self.user_suggest_visible = False

    def _update_user_suggestions(self):
        if self.suppress_user_suggest_count > 0:
            self.suppress_user_suggest_count -= 1
            return
        if self.suppress_user_suggest_until_key:
            return
        if not self.user_listbox:
            return
        entry = self.entries.get("kullanici")
        if not entry:
            return
        current = entry.get()
        if not current.strip():
            self._hide_user_suggestions()
            return
        values = [v for v in self._get_filtered_user_values(current) if v]
        self.user_listbox.delete(0, tk.END)
        for v in values:
            self.user_listbox.insert(tk.END, v)
        if values:
            self._set_user_listbox_height(len(values))
            self._position_user_suggestions()
            self.user_suggest_win.deiconify()
            self.user_suggest_visible = True
            self._ensure_user_listbox_selection()
        else:
            self._hide_user_suggestions()

    def _on_user_listbox_select(self, _event):
        self._accept_user_listbox_selection()
        self._focus_next_from_user_entry()

    def _accept_user_listbox_selection(self):
        if not self.user_listbox:
            return
        selection = self.user_listbox.curselection()
        if not selection:
            return
        value = self.user_listbox.get(selection[0])
        entry = self.entries.get("kullanici")
        if entry:
            entry.delete(0, tk.END)
            entry.insert(0, value)
            entry.icursor(tk.END)
            entry.focus_set()
            self._sync_user_details_from_user(force=True)
        self._hide_user_suggestions()

    def _focus_next_from_user_entry(self):
        entry = self.entries.get("kullanici")
        if not entry:
            return
        next_widget = entry.tk_focusNext()
        if next_widget:
            next_widget.focus_set()

    def _on_entry_enter_next(self, event):
        widget = event.widget
        if not widget:
            return "break"
        next_widget = widget.tk_focusNext()
        if next_widget:
            next_widget.focus_set()
        return "break"

    def _on_teslimat_durum_change(self):
        value = (self.teslimat_durum_var.get() or "").strip()
        if not value:
            return
        if not self._ensure_editable("Teslimat durumu", auto_continue=True):
            self.teslimat_durum_var.set("")
            return

        durum_entry = self.entries.get("durum")
        durum_val = (durum_entry.get() if durum_entry else "").strip()
        if not self._validate_teslimat_choice(value, durum_val):
            self.teslimat_durum_var.set("")
            return

        self._apply_teslimat_durum_to_form(value)

    def _on_durum_change(self):
        durum_entry = self.entries.get("durum")
        durum_val = (durum_entry.get() if durum_entry else "").strip()
        if durum_val == "AKTİF":
            self.teslimat_durum_var.set("")
        self._update_teslimat_durum_options()

    def _update_teslimat_durum_options(self):
        if self.teslimat_durum_combo is None:
            return
        durum_entry = self.entries.get("durum")
        durum_val = (durum_entry.get() if durum_entry else "").strip()
        current = (self.teslimat_durum_var.get() or "").strip()
        allowed = self._get_allowed_teslimat_options(durum_val, current)

        self.teslimat_durum_combo.configure(values=allowed)
        if current not in allowed:
            self.teslimat_durum_var.set("")

    def _get_allowed_teslimat_options(self, durum_val: str, current: str):
        if durum_val == "DEPO":
            allowed = ["Zimmet Ver", "Servis Formu Hazırla", ""]
        elif durum_val == "AKTİF":
            allowed = ["Zimmet İade Al", "Servis Formu Hazırla", ""]
        elif durum_val == "SERVİSTE":
            allowed = ["Servis Formu Hazırla", ""]
        else:
            allowed = ["Servis Formu Hazırla", ""]
        if current in ("Zimmet İade Al", "Servis Formu Hazırla") and current not in allowed:
            allowed = [current, *allowed]
        return allowed

    def _validate_teslimat_choice(self, value: str, durum_val: str):
        if value == "Zimmet Ver" and durum_val != "DEPO":
            messagebox.showwarning("Uyarı", "Zimmet Ver sadece durumu DEPO olan kayıtlarda uygulanabilir.")
            return False
        if value == "Zimmet İade Al" and durum_val != "AKTİF":
            messagebox.showwarning("Uyarı", "Zimmet İade Al sadece durumu AKTİF olan kayıtlarda uygulanabilir.")
            return False
        return True

    def _apply_teslimat_durum_to_form(self, value: Optional[str] = None):
        if value is None:
            value = (self.teslimat_durum_var.get() or "").strip()
        if not value:
            return

        user_entry = self.entries.get("kullanici")
        tckn_entry = self.entries.get("tckn")
        birim_entry = self.entries.get("birim")
        durum_entry = self.entries.get("durum")

        if value == "Zimmet İade Al":
            if user_entry:
                user_entry.delete(0, tk.END)
            self.user_var.set("")
            if tckn_entry:
                tckn_entry.delete(0, tk.END)
            if birim_entry:
                if hasattr(birim_entry, "set"):
                    birim_entry.set("BİLGİ İŞLEM VE İLETİŞİM TAKIMI")
                else:
                    birim_entry.delete(0, tk.END)
                    birim_entry.insert(0, "BİLGİ İŞLEM VE İLETİŞİM TAKIMI")
            if durum_entry:
                if hasattr(durum_entry, "set"):
                    durum_entry.set("DEPO")
                else:
                    durum_entry.delete(0, tk.END)
                    durum_entry.insert(0, "DEPO")
        elif value == "Zimmet Ver":
            # Simdilik otomasyon yok, sadece durum secimi olarak tutulur.
            pass
        elif value == "Servis Formu Hazırla":
            if durum_entry:
                if hasattr(durum_entry, "set"):
                    durum_entry.set("SERVİSTE")
                else:
                    durum_entry.delete(0, tk.END)
                    durum_entry.insert(0, "SERVİSTE")
        self._update_teslimat_durum_options()

    def _sync_teslim_status_from_form(self):
        durum_entry = self.entries.get("durum")

        durum_val = durum_entry.get().strip() if durum_entry else ""
        if durum_val == "AKTİF":
            self.teslimat_durum_var.set("")
        self._update_teslimat_durum_options()

    def _log_teslimat_action(self, data, old_row, teslimat):
        if not teslimat:
            return

        sicil_no = data.get("sicil_no", "")
        seri_no = data.get("seri_no", "")
        tur = data.get("tur", "")
        marka = data.get("marka", "")
        model = data.get("model", "")

        if teslimat == "Zimmet Ver":
            detail = (
                f"sicil_no={sicil_no}; seri_no={seri_no}; "
                f"tur={tur}; marka={marka}; model={model}; "
                f"kullanici={data.get('kullanici','')}; tckn={data.get('tckn','')}; "
                f"birim={data.get('birim','')}; notlar={data.get('notlar','')}"
            )
            write_log(self.current_user["username"], "ZIMMET_VER", "OK", detail)
        elif teslimat == "Zimmet İade Al":
            old_user = old_row["kullanici"] if old_row else ""
            old_tckn = old_row["tckn"] if old_row else ""
            old_birim = old_row["birim"] if old_row else ""
            old_notlar = old_row["notlar"] if old_row else ""
            detail = (
                f"sicil_no={sicil_no}; seri_no={seri_no}; "
                f"tur={tur}; marka={marka}; model={model}; "
                f"iade_kullanici={old_user}; iade_tckn={old_tckn}; iade_birim={old_birim}; "
                f"onceki_notlar={old_notlar}; yeni_notlar={data.get('notlar','')}"
            )
            write_log(self.current_user["username"], "ZIMMET_IADE_AL", "OK", detail)
        elif teslimat == "Servis Formu Hazırla":
            detail = (
                f"sicil_no={sicil_no}; seri_no={seri_no}; "
                f"kullanici={data.get('kullanici','')}; tckn={data.get('tckn','')}; "
                f"birim={data.get('birim','')}; durum={data.get('durum','')}; "
                f"notlar={data.get('notlar','')}"
            )
            write_log(self.current_user["username"], "SERVIS_FORMU_HAZIRLA", "OK", detail)

    def _move_user_listbox_selection(self, delta: int):
        if not self.user_listbox:
            return
        size = self.user_listbox.size()
        if size == 0:
            return
        sel = self.user_listbox.curselection()
        if not sel:
            idx = 0 if delta >= 0 else size - 1
        else:
            idx = sel[0] + delta
            idx = max(0, min(size - 1, idx))
        self.user_listbox.selection_clear(0, tk.END)
        self.user_listbox.selection_set(idx)
        self.user_listbox.activate(idx)
        self.user_listbox.see(idx)

    def _ensure_user_listbox_selection(self):
        if not self.user_listbox:
            return
        if self.user_listbox.size() == 0:
            return
        if not self.user_listbox.curselection():
            self.user_listbox.selection_set(0)
            self.user_listbox.activate(0)

    def _set_user_listbox_height(self, item_count: int):
        if not self.user_listbox:
            return
        height = min(self.user_listbox_max_items, max(1, item_count))
        self.user_listbox.configure(height=height)

    def _user_listbox_height_px(self):
        if not self.user_listbox:
            return 120
        try:
            row_h = int(self.user_listbox.cget("font") and self.user_listbox.winfo_fpixels("1.2c"))
        except tk.TclError:
            row_h = 18
        height = max(1, int(self.user_listbox.cget("height")))
        return (row_h * height) + 6

    def _normalize_user_text(self, text: str):
        s = (text or "").strip()
        if not s:
            return ""
        tr_map = str.maketrans({
            "ı": "i", "İ": "i",
            "ş": "s", "Ş": "s",
            "ğ": "g", "Ğ": "g",
            "ü": "u", "Ü": "u",
            "ö": "o", "Ö": "o",
            "ç": "c", "Ç": "c",
        })
        s = s.translate(tr_map)
        s = unicodedata.normalize("NFKD", s)
        s = "".join(ch for ch in s if not unicodedata.combining(ch))
        return s.casefold()

    def _get_filtered_user_values(self, query: str):
        if not self.user_all_values:
            return [""]
        norm_q = self._normalize_user_text(query)
        if not norm_q:
            return self.user_all_values
        return [
            v for v in self.user_all_values
            if v and self._normalize_user_text(v).startswith(norm_q)
        ]

    def export_csv(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "CSV dışa aktarma sadece admin kullanıcıya açıktır.")
            return

        rows = [self.tree.item(item, "values") for item in self.tree.get_children()]
        if not rows:
            messagebox.showwarning("Uyarı", "Dışa aktarılacak kayıt yok.")
            return

        path = filedialog.asksaveasfilename(
            title="CSV Kaydet",
            defaultextension=".csv",
            filetypes=[("CSV Dosyaları", "*.csv"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            return

        headers = [
            "id",
            "kullanici",
            "tckn",
            "birim",
            "sicil_no",
            "tur",
            "marka",
            "model",
            "seri_no",
            
            "durum",
            "Gegelis_tarih",
            "islemci",
            "bellek",
            "hdd Kapasite",
            "ssd Kapasite",
            "olcu Birimi",
            "Fiyat",
            "saglama_sekli",
            "pc_adi",
            "notlar",
            "guncelleme",
        ]

        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";", quoting=csv.QUOTE_MINIMAL)
            writer.writerow(headers)
            writer.writerows(rows)

        write_log(self.current_user["username"], "EXPORT_CSV", "OK", f"path={path}; rows={len(rows)}")
        messagebox.showinfo("Bilgi", "CSV dışa aktarma tamamlandi.")

    def export_excel(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Excel dışa aktarma sadece admin kullanıcıya açıktır.")
            return

        rows = [self.tree.item(item, "values") for item in self.tree.get_children()]
        if not rows:
            messagebox.showwarning("Uyarı", "Dışa aktarılacak kayıt yok.")
            return

        path = filedialog.asksaveasfilename(
            title="Excel Kaydet",
            defaultextension=".xlsx",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            return

        try:
            from openpyxl import Workbook
        except ImportError:
            messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
            return

        headers = [
            "id",
            "kullanici",
            "tckn",
            "birim",
            "sicil_no",
            "tur",
            "marka",
            "model",
            "seri_no",
            "durum",
            "Gegelis_tarih",
            "islemci",
            "bellek",
            "hdd Kapasite",
            "ssd Kapasite",
            "olcu Birimi",
            "Fiyat",
            "saglama_sekli",
            "pc_adi",
            "notlar",
            "guncelleme",
        ]

        wb = Workbook()
        ws = wb.active
        ws.title = "Envanter"
        ws.append(headers)
        for row in rows:
            ws.append(list(row))

        wb.save(path)
        write_log(self.current_user["username"], "EXPORT_XLSX", "OK", f"path={path}; rows={len(rows)}")
        messagebox.showinfo("Bilgi", "Excel dışa aktarma tamamlandi.")

    def export_report_excel(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Rapor sadece admin kullanıcıya açıktır.")
            return

        rows = [self.tree.item(item, "values") for item in self.tree.get_children()]
        if not rows:
            messagebox.showwarning("Uyarı", "Raporlanacak kayıt yok.")
            return

        path = filedialog.asksaveasfilename(
            title="Rapor Kaydet",
            defaultextension=".xlsx",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            return

        if not self._write_report_excel(path, rows):
            return
        write_log(self.current_user["username"], "EXPORT_REPORT_XLSX", "OK", f"path={path}; rows={len(rows)}")
        messagebox.showinfo("Bilgi", "Rapor Excel olarak kaydedildi.")

    def show_report_preview(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Rapor sadece admin kullanıcıya açıktır.")
            return

        rows = [self.tree.item(item, "values") for item in self.tree.get_children()]
        rows = self._exclude_devir_rows(rows)
        if not rows:
            messagebox.showwarning("Uyarı", "Raporlanacak kayıt yok.")
            return

        summary = self._build_report_summary(rows)

        dialog = tk.Toplevel(self.root)
        dialog.title("Özet Rapor Önizleme")
        dialog.geometry("1200x700")
        dialog.transient(self.root)
        dialog.grab_set()

        header_frame = ttk.Frame(dialog, padding=8)
        header_frame.pack(fill="x")
        ttk.Label(header_frame, text="Özet Rapor Önizleme", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header_frame,
            text=f"Rapor Tarihi: {now_iso()}",
            style="Muted.TLabel",
        ).pack(anchor="w")

        notebook = ttk.Notebook(dialog)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)

        tab_ozet = ttk.Frame(notebook, padding=6)
        tab_combo = ttk.Frame(notebook, padding=6)
        tab_brand_model = ttk.Frame(notebook, padding=6)
        tab_birim = ttk.Frame(notebook, padding=6)
        notebook.add(tab_ozet, text="Ozet")
        notebook.add(tab_combo, text="Tur-Marka-Model")
        notebook.add(tab_brand_model, text="Marka-Model")
        notebook.add(tab_birim, text="Birim Marka-Model")

        self._fill_report_summary_tab(tab_ozet, summary)
        self._fill_report_combo_tab(tab_combo, summary)
        self._fill_report_brand_model_tab(tab_brand_model, rows)
        self._fill_report_birim_tab(tab_birim, rows)

        btn_frame = ttk.Frame(dialog, padding=8)
        btn_frame.pack(fill="x")

        def on_save():
            path = filedialog.asksaveasfilename(
                title="Rapor Kaydet",
                defaultextension=".xlsx",
                filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
            )
            if not path:
                return
            if not self._write_report_excel(path, rows):
                return
            write_log(self.current_user["username"], "EXPORT_REPORT_XLSX", "OK", f"path={path}; rows={len(rows)}")
            messagebox.showinfo("Bilgi", "Rapor Excel olarak kaydedildi.")

        ttk.Button(btn_frame, text="Excel'e Kaydet", command=on_save, style="Report.TButton").pack(side="right")
        ttk.Button(btn_frame, text="Kapat", command=dialog.destroy, style="Soft.TButton").pack(side="right", padx=(0, 8))

    def show_user_summary_report(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Rapor sadece admin kullanıcıya açıktır.")
            return

        q = self.search_var.get().strip()
        dep = self.filter_birim_var.get().strip()
        dur = self.filter_durum_var.get().strip()
        tur = self.filter_tur_var.get().strip()
        marka = self.filter_marka_var.get().strip()
        model = self.filter_model_var.get().strip()

        where = []
        params = []

        self._append_birim_filter(where, params, dep)

        if dur and dur != ALL_STATUSES:
            where.append("durum = ?")
            params.append(dur)

        if tur and tur != ALL_TYPES:
            where.append("tur = ?")
            params.append(tur)

        if marka and marka != ALL_BRANDS:
            where.append("marka = ?")
            params.append(marka)

        if model and model != ALL_MODELS:
            where.append("model = ?")
            params.append(model)

        sql = self._base_query()
        if where:
            sql += " WHERE " + " AND ".join(where)
        rows = self.conn.execute(sql, tuple(params)).fetchall()
        rows = self._apply_asset_search(rows, q)
        rows = self._exclude_devir_rows(rows)

        if not rows:
            messagebox.showwarning("Uyarı", "Raporlanacak kayıt yok.")
            return

        type_labels = list(BILGISAYAR_TURU_VALUES)
        extra_type_label = "DİĞER"
        type_labels.append(extra_type_label)
        type_key_map = {self._normalize_user_text(t): t for t in BILGISAYAR_TURU_VALUES}

        user_stats = {}
        user_display = {}

        for row in rows:
            user_name = (row["kullanici"] or "").strip() or "Bilinmiyor"
            user_key = self._normalize_user_text(user_name) or "bilinmiyor"
            if user_key not in user_stats:
                user_stats[user_key] = Counter()
                user_display[user_key] = user_name

            tur_text = self._normalize_user_text(row["tur"] or "")
            tur_label = type_key_map.get(tur_text, extra_type_label)
            user_stats[user_key]["Toplam"] += 1
            user_stats[user_key][tur_label] += 1

        sorted_items = sorted(
            user_stats.items(),
            key=lambda item: (-item[1].get("Toplam", 0), user_display[item[0]].casefold()),
        )

        dialog = tk.Toplevel(self.root)
        dialog.title("Kullanıcı Bazlı Özet")
        dialog.geometry("1200x720")
        dialog.transient(self.root)
        dialog.grab_set()

        header_frame = ttk.Frame(dialog, padding=8)
        header_frame.pack(fill="x")
        ttk.Label(header_frame, text="Kullanıcı Bazlı Özet Rapor", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header_frame,
            text=f"Rapor Tarihi: {now_iso()}",
            style="Muted.TLabel",
        ).pack(anchor="w")

        total_products = len(rows)
        total_users = len(user_stats)
        ttk.Label(
            header_frame,
            text=f"Toplam Ürün: {total_products} | Kullanıcı Sayısı: {total_users}",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        notebook = ttk.Notebook(dialog)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)

        tab_users = ttk.Frame(notebook, padding=6)
        notebook.add(tab_users, text="Kullanıcı Özeti")

        table_frame = ttk.Frame(tab_users)
        table_frame.pack(fill="both", expand=True)

        columns = ["kullanici", "toplam"] + type_labels
        tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        tree.heading("kullanici", text="Kullanıcı")
        tree.heading("toplam", text="Toplam")
        tree.column("kullanici", width=260, anchor="w")
        tree.column("toplam", width=80, anchor="center")
        self._style_total_row(tree)

        for t in type_labels:
            tree.heading(t, text=t)
            tree.column(t, width=90, anchor="center")

        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=y_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        for user_key, counts in sorted_items:
            values = [
                user_display[user_key],
                counts.get("Toplam", 0),
            ]
            for t in type_labels:
                values.append(counts.get(t, 0))
            tree.insert("", "end", values=values)
        total_counts = Counter()
        for _user_key, counts in sorted_items:
            for k, v in counts.items():
                total_counts[k] += v
        total_values = ["TOPLAM", total_counts.get("Toplam", 0)]
        for t in type_labels:
            total_values.append(total_counts.get(t, 0))
        tree.insert("", "end", values=total_values, tags=("total_row",))

        btn_frame = ttk.Frame(dialog, padding=8)
        btn_frame.pack(fill="x")
        ttk.Button(
            btn_frame,
            text="Excel'e Kaydet",
            command=lambda: self._export_user_summary_excel(type_labels, sorted_items, user_display, rows),
            style="Report.TButton",
        ).pack(side="right")
        ttk.Button(btn_frame, text="Kapat", command=dialog.destroy, style="Soft.TButton").pack(side="right")

    def show_stock_report(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Rapor sadece admin kullanıcıya açıktır.")
            return

        rows = [self.tree.item(item, "values") for item in self.tree.get_children()]
        rows = self._exclude_devir_rows(rows)
        rows = [r for r in rows if (self._get_row_value(r, "durum") or "").strip().upper() != "AKTİF"]
        if not rows:
            messagebox.showwarning("Uyarı", "Stokta kayıt bulunamadı.")
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Stok Raporu")
        dialog.geometry("1200x720")
        dialog.transient(self.root)
        dialog.grab_set()

        header_frame = ttk.Frame(dialog, padding=8)
        header_frame.pack(fill="x")
        ttk.Label(header_frame, text="Stok Raporu (AKTİF ve DEVİR hariç)", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header_frame,
            text=f"Rapor Tarihi: {now_iso()}",
            style="Muted.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            header_frame,
            text=f"Toplam Stok: {len(rows)}",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        table_frame = ttk.Frame(dialog, padding=8)
        table_frame.pack(fill="both", expand=True)

        columns = self.columns
        tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        headings = getattr(self, "column_headings", {})
        widths = getattr(self, "column_widths", {})
        for col in columns:
            tree.heading(col, text=headings.get(col, col))
            tree.column(col, width=widths.get(col, 120), anchor="center")

        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        for row in rows:
            tree.insert("", "end", values=row)

        btn_frame = ttk.Frame(dialog, padding=8)
        btn_frame.pack(fill="x")
        ttk.Button(
            btn_frame,
            text="Excel'e Kaydet",
            command=lambda: self._export_stock_report_excel(rows),
            style="Report.TButton",
        ).pack(side="right")
        ttk.Button(btn_frame, text="Kapat", command=dialog.destroy, style="Soft.TButton").pack(side="right")

    def _export_stock_report_excel(self, rows):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill
        except ImportError:
            messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
            return

        path = filedialog.asksaveasfilename(
            title="Stok Raporu Kaydet",
            defaultextension=".xlsx",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            return

        wb = Workbook()
        ws = wb.active
        ws.title = "Stok Raporu"

        headers = [
            "ID",
            "Kullanıcı Adı",
            "TCKN",
            "Birimi",
            "Sicil No",
            "Tür",
            "Marka",
            "Model",
            "Seri No",
            "Durum",
            "Geliş Tarihi",
            "İşlemci",
            "Bellek",
            "HDD Kapasite",
            "SSD Kapasite",
            "Ölçü Birimi",
            "Fiyat",
            "Sağlama Şekli",
            "PC Adı",
            "Notlar",
            "Güncelleme",
        ]
        ws.append(headers)

        header_fill = PatternFill("solid", fgColor="E2E8F0")
        for col_idx, _h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for row in rows:
            ws.append(list(row))

        self._autosize_worksheet(ws)

        try:
            wb.save(path)
        except OSError:
            messagebox.showerror("Hata", "Dosya kaydedilemedi. Dosya açik olabilir.")
            return

        write_log(self.current_user["username"], "EXPORT_STOCK_REPORT_XLSX", "OK", f"path={path}")
        messagebox.showinfo("Bilgi", "Stok raporu Excel olarak kaydedildi.")

    def _export_user_summary_excel(self, type_labels, sorted_items, user_display, rows):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill
        except ImportError:
            messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
            return

        path = filedialog.asksaveasfilename(
            title="Kullanıcı Raporu Kaydet",
            defaultextension=".xlsx",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            return

        wb = Workbook()
        ws = wb.active
        ws.title = "Kullanıcı Özeti"

        headers = ["Kullanıcı", "Toplam"] + list(type_labels)
        ws.append(headers)

        header_fill = PatternFill("solid", fgColor="E2E8F0")
        for col_idx, _h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for user_key, counts in sorted_items:
            row_vals = [user_display[user_key], counts.get("Toplam", 0)]
            for t in type_labels:
                row_vals.append(counts.get(t, 0))
            ws.append(row_vals)
        total_counts = Counter()
        for _user_key, counts in sorted_items:
            for k, v in counts.items():
                total_counts[k] += v
        total_row = ["TOPLAM", total_counts.get("Toplam", 0)]
        for t in type_labels:
            total_row.append(total_counts.get(t, 0))
        ws.append(total_row)
        self._bold_row(ws, ws.max_row)
        self._bold_row(ws, ws.max_row)

        self._autosize_worksheet(ws)

        try:
            wb.save(path)
        except OSError:
            messagebox.showerror("Hata", "Dosya kaydedilemedi. Dosya açik olabilir.")
            return

        write_log(self.current_user["username"], "EXPORT_USER_REPORT_XLSX", "OK", f"path={path}")
        messagebox.showinfo("Bilgi", "Kullanıcı raporu Excel olarak kaydedildi.")

    def _build_report_summary(self, rows):
        col_index = {name: idx for idx, name in enumerate(self.columns)}
        idx_durum = col_index.get("durum")
        idx_tur = col_index.get("tur")
        idx_marka = col_index.get("marka")
        idx_model = col_index.get("model")

        tur_durum_counts = {}
        durum_values = []
        if idx_durum is not None:
            durum_values = list(STATUS_VALUES)

        for row in rows:
            durum_val = row[idx_durum] if idx_durum is not None else None
            tur_val = row[idx_tur] if idx_tur is not None else None
            durum_key = (durum_val or "BOS").strip() or "BOS"
            tur_key = (tur_val or "BOS").strip() or "BOS"
            if durum_key not in durum_values:
                durum_values.append(durum_key)
            tur_durum_counts.setdefault(tur_key, Counter())
            tur_durum_counts[tur_key][durum_key] += 1

        combo_counts = {}
        for row in rows:
            durum_val = row[idx_durum] if idx_durum is not None else None
            tur_val = row[idx_tur] if idx_tur is not None else None
            marka_val = row[idx_marka] if idx_marka is not None else None
            model_val = row[idx_model] if idx_model is not None else None

            durum_key = (durum_val or "BOS").strip() or "BOS"
            tur_key = (tur_val or "BOS").strip() or "BOS"
            marka_key = (marka_val or "BOS").strip() or "BOS"
            model_key = (model_val or "BOS").strip() or "BOS"

            if durum_key not in durum_values:
                durum_values.append(durum_key)

            combo_counts.setdefault((tur_key, marka_key, model_key), Counter())
            combo_counts[(tur_key, marka_key, model_key)][durum_key] += 1

        return {
            "durum_values": durum_values,
            "tur_durum_counts": tur_durum_counts,
            "combo_counts": combo_counts,
        }

    def _fill_report_summary_tab(self, parent, summary):
        durum_values = summary["durum_values"]
        tur_durum_counts = summary["tur_durum_counts"]

        search_frame = ttk.Frame(parent)
        search_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(search_frame, text="Ara:", style="Muted.TLabel").pack(side="left")
        search_var = tk.StringVar()
        search_entry = ttk.Entry(search_frame, textvariable=search_var, width=40)
        search_entry.pack(side="left", padx=(6, 0))

        columns = ("Tur", *durum_values, "Toplam", *[f"{d} %" for d in durum_values], "Toplam %")
        tree = ttk.Treeview(parent, columns=columns, show="headings", height=16)
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, width=110, anchor="center")
        self._style_total_row(tree)

        y_scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=1, column=0, sticky="nsew")
        y_scroll.grid(row=1, column=1, sticky="ns")
        x_scroll.grid(row=2, column=0, sticky="ew")
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        data_rows = []
        for tur_key in sorted(tur_durum_counts.keys()):
            row_counts = tur_durum_counts[tur_key]
            row_total = 0
            row_vals = [tur_key]
            for durum_key in durum_values:
                count = row_counts.get(durum_key, 0)
                row_vals.append(count)
                row_total += count
            row_vals.append(row_total)
            for durum_key in durum_values:
                pct = (row_counts.get(durum_key, 0) / row_total * 100) if row_total else 0
                row_vals.append(round(pct, 2))
            row_vals.append(100.0 if row_total else 0.0)
            data_rows.append(row_vals)

        def render_rows(filtered_rows):
            for item in tree.get_children():
                tree.delete(item)
            grand_totals = Counter()
            total_sum = 0
            for row_vals in filtered_rows:
                tree.insert("", "end", values=row_vals)
                for i, durum_key in enumerate(durum_values, start=1):
                    grand_totals[durum_key] += int(row_vals[i])
                total_sum += int(row_vals[len(durum_values) + 1])

            total_row = ["TOPLAM"]
            for durum_key in durum_values:
                total_row.append(grand_totals.get(durum_key, 0))
            total_row.append(total_sum)
            for durum_key in durum_values:
                pct = (grand_totals.get(durum_key, 0) / total_sum * 100) if total_sum else 0
                total_row.append(round(pct, 2))
            total_row.append(100.0 if total_sum else 0.0)
            tree.insert("", "end", values=total_row, tags=("total_row",))

        def apply_search(*_):
            q = (search_var.get() or "").strip().casefold()
            if not q:
                render_rows(data_rows)
                return
            filtered = []
            for row_vals in data_rows:
                hay = " ".join(str(v) for v in row_vals).casefold()
                if q in hay:
                    filtered.append(row_vals)
            render_rows(filtered)

        render_rows(data_rows)
        try:
            search_var.trace_add("write", apply_search)
        except AttributeError:
            search_var.trace("w", apply_search)

    def _fill_report_combo_tab(self, parent, summary):
        durum_values = summary["durum_values"]
        combo_counts = summary["combo_counts"]

        search_frame = ttk.Frame(parent)
        search_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(search_frame, text="Ara:", style="Muted.TLabel").pack(side="left")
        search_var = tk.StringVar()
        search_entry = ttk.Entry(search_frame, textvariable=search_var, width=40)
        search_entry.pack(side="left", padx=(6, 0))

        columns = ("Tur", "Marka", "Model", *durum_values, "Toplam")
        tree = ttk.Treeview(parent, columns=columns, show="headings", height=16)
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, width=120, anchor="center")
        self._style_total_row(tree)

        y_scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=1, column=0, sticky="nsew")
        y_scroll.grid(row=1, column=1, sticky="ns")
        x_scroll.grid(row=2, column=0, sticky="ew")
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        data_rows = []
        for tur_key, marka_key, model_key in sorted(combo_counts.keys(), key=lambda k: (k[0].casefold(), k[1].casefold(), k[2].casefold())):
            row_counts = combo_counts[(tur_key, marka_key, model_key)]
            row_total = 0
            row_vals = [tur_key, marka_key, model_key]
            for durum_key in durum_values:
                count = row_counts.get(durum_key, 0)
                row_vals.append(count)
                row_total += count
            row_vals.append(row_total)
            data_rows.append(row_vals)

        def render_rows(filtered_rows):
            for item in tree.get_children():
                tree.delete(item)
            combo_grand = Counter()
            total_sum = 0
            for row_vals in filtered_rows:
                tree.insert("", "end", values=row_vals)
                for i, durum_key in enumerate(durum_values, start=3):
                    combo_grand[durum_key] += int(row_vals[i])
                total_sum += int(row_vals[len(durum_values) + 3])

            total_row = ["TOPLAM", "", ""]
            for durum_key in durum_values:
                total_row.append(combo_grand.get(durum_key, 0))
            total_row.append(total_sum)
            tree.insert("", "end", values=total_row, tags=("total_row",))

        def apply_search(*_):
            q = (search_var.get() or "").strip().casefold()
            if not q:
                render_rows(data_rows)
                return
            filtered = []
            for row_vals in data_rows:
                hay = " ".join(str(v) for v in row_vals).casefold()
                if q in hay:
                    filtered.append(row_vals)
            render_rows(filtered)

        render_rows(data_rows)
        try:
            search_var.trace_add("write", apply_search)
        except AttributeError:
            search_var.trace("w", apply_search)

    def _fill_report_birim_tab(self, parent, rows):
        info_frame = ttk.Frame(parent)
        info_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(
            info_frame,
            text="Masaüstü, Dizüstü ve Tablet cihazları Birim/Marka/Model bazında listelenir.",
            style="Muted.TLabel",
        ).pack(side="left")

        columns = ("Birim", "Tur", "Marka", "Model", "Adet")
        tree = ttk.Treeview(parent, columns=columns, show="headings", height=16)
        for col in columns:
            tree.heading(col, text=col)
        tree.column("Birim", width=220, anchor="w")
        tree.column("Tur", width=90, anchor="center")
        tree.column("Marka", width=140, anchor="w")
        tree.column("Model", width=160, anchor="w")
        tree.column("Adet", width=70, anchor="center")
        self._style_total_row(tree)

        y_scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=1, column=0, sticky="nsew")
        y_scroll.grid(row=1, column=1, sticky="ns")
        x_scroll.grid(row=2, column=0, sticky="ew")
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        allowed_types = {"MASAÜSTÜ", "DİZÜSTÜ", "TABLET"}
        birim_counts = Counter()
        for row in rows:
            tur_val = self._get_row_value(row, "tur")
            tur_val = (tur_val or "").strip().upper()
            if tur_val not in allowed_types:
                continue
            birim_val = (self._get_row_value(row, "birim") or "").strip() or "Birim Yok"
            marka_val = (self._get_row_value(row, "marka") or "").strip() or "-"
            model_val = (self._get_row_value(row, "model") or "").strip() or "-"
            birim_counts[(birim_val, tur_val, marka_val, model_val)] += 1

        for (birim_val, tur_val, marka_val, model_val), adet in sorted(
            birim_counts.items(),
            key=lambda item: (item[0][0].casefold(), item[0][1], item[0][2].casefold(), item[0][3].casefold()),
        ):
            tree.insert("", "end", values=(birim_val, tur_val, marka_val, model_val, adet))
        total_adet = sum(birim_counts.values())
        tree.insert("", "end", values=("TOPLAM", "", "", "", total_adet), tags=("total_row",))

    def _fill_report_brand_model_tab(self, parent, rows):
        info_frame = ttk.Frame(parent)
        info_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(
            info_frame,
            text="Marka ve Model bazında cihaz sayıları listelenir.",
            style="Muted.TLabel",
        ).pack(side="left")

        columns = ("Marka", "Model", "Tur", "Adet")
        tree = ttk.Treeview(parent, columns=columns, show="headings", height=16)
        for col in columns:
            tree.heading(col, text=col)
        tree.column("Marka", width=200, anchor="w")
        tree.column("Model", width=220, anchor="w")
        tree.column("Tur", width=120, anchor="center")
        tree.column("Adet", width=90, anchor="center")
        self._style_total_row(tree)

        y_scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=y_scroll.set)
        tree.grid(row=1, column=0, sticky="nsew")
        y_scroll.grid(row=1, column=1, sticky="ns")
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        counts = Counter()
        for row in rows:
            marka_val = self._get_row_value(row, "marka")
            model_val = self._get_row_value(row, "model")
            tur_val = self._get_row_value(row, "tur")
            marka_key = (marka_val or "").strip() or "BOS"
            model_key = (model_val or "").strip() or "BOS"
            tur_key = (tur_val or "").strip() or "BOS"
            counts[(marka_key, model_key, tur_key)] += 1

        for (marka_key, model_key, tur_key), adet in sorted(
            counts.items(), key=lambda item: (item[0][0].casefold(), item[0][1].casefold(), item[0][2].casefold())
        ):
            tree.insert("", "end", values=(marka_key, model_key, tur_key, adet))
        tree.insert("", "end", values=("TOPLAM", "", "", sum(counts.values())), tags=("total_row",))

    def _write_report_excel(self, path, rows):
        try:
            from openpyxl import Workbook
        except ImportError:
            messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
            return False

        rows = self._exclude_devir_rows(rows)
        if not rows:
            messagebox.showwarning("Uyarı", "Raporlanacak kayıt yok.")
            return False

        summary = self._build_report_summary(rows)
        durum_values = summary["durum_values"]
        tur_durum_counts = summary["tur_durum_counts"]
        combo_counts = summary["combo_counts"]

        wb = Workbook()
        ws = wb.active
        ws.title = "Ozet"
        ws.append(["Rapor Tarihi", now_iso()])
        ws.append([])

        header = ["Tur", *durum_values, "Toplam", *[f"{d} %" for d in durum_values], "Toplam %"]
        ws.append(header)

        grand_totals = Counter()
        grand_total_sum = 0
        for tur_key in sorted(tur_durum_counts.keys()):
            row_counts = tur_durum_counts[tur_key]
            row_total = 0
            row_vals = [tur_key]
            for durum_key in durum_values:
                count = row_counts.get(durum_key, 0)
                row_vals.append(count)
                row_total += count
                grand_totals[durum_key] += count
            grand_total_sum += row_total
            row_vals.append(row_total)
            for durum_key in durum_values:
                pct = (row_counts.get(durum_key, 0) / row_total * 100) if row_total else 0
                row_vals.append(round(pct, 2))
            row_vals.append(100.0 if row_total else 0.0)
            ws.append(row_vals)

        total_row = ["TOPLAM"]
        total_sum = 0
        for durum_key in durum_values:
            count = grand_totals.get(durum_key, 0)
            total_row.append(count)
            total_sum += count
        total_row.append(total_sum)
        for durum_key in durum_values:
            pct = (grand_totals.get(durum_key, 0) / total_sum * 100) if total_sum else 0
            total_row.append(round(pct, 2))
        total_row.append(100.0 if total_sum else 0.0)
        ws.append(total_row)

        ws2 = wb.create_sheet("Tur-Marka-Model")
        ws2.append(["Rapor Tarihi", now_iso()])
        ws2.append([])
        ws2.append(["Tur", "Marka", "Model", *durum_values, "Toplam"])

        combo_grand = Counter()
        combo_total_sum = 0
        for tur_key, marka_key, model_key in sorted(combo_counts.keys(), key=lambda k: (k[0].casefold(), k[1].casefold(), k[2].casefold())):
            row_counts = combo_counts[(tur_key, marka_key, model_key)]
            row_total = 0
            row_vals = [tur_key, marka_key, model_key]
            for durum_key in durum_values:
                count = row_counts.get(durum_key, 0)
                row_vals.append(count)
                row_total += count
                combo_grand[durum_key] += count
            combo_total_sum += row_total
            row_vals.append(row_total)
            ws2.append(row_vals)

        total_row2 = ["TOPLAM", "", ""]
        total_sum2 = 0
        for durum_key in durum_values:
            count = combo_grand.get(durum_key, 0)
            total_row2.append(count)
            total_sum2 += count
        total_row2.append(total_sum2)
        ws2.append(total_row2)
        self._bold_row(ws2, ws2.max_row)

        ws3 = wb.create_sheet("Birim Marka-Model")
        ws3.append(["Rapor Tarihi", now_iso()])
        ws3.append([])
        ws3.append(["Birim", "Tur", "Marka", "Model", "Adet"])

        allowed_types = {"MASAÜSTÜ", "DİZÜSTÜ", "TABLET"}
        birim_counts = Counter()
        for row in rows:
            tur_val = (row[5] if isinstance(row, (list, tuple)) else row["tur"]) if row is not None else ""
            tur_val = (tur_val or "").strip().upper()
            if tur_val not in allowed_types:
                continue
            if isinstance(row, (list, tuple)):
                birim_val = (row[3] or "").strip() or "Birim Yok"
                marka_val = (row[6] or "").strip() or "-"
                model_val = (row[7] or "").strip() or "-"
            else:
                birim_val = (row["birim"] or "").strip() or "Birim Yok"
                marka_val = (row["marka"] or "").strip() or "-"
                model_val = (row["model"] or "").strip() or "-"
            birim_counts[(birim_val, tur_val, marka_val, model_val)] += 1

        for (birim_val, tur_val, marka_val, model_val), adet in sorted(
            birim_counts.items(),
            key=lambda item: (item[0][0].casefold(), item[0][1], item[0][2].casefold(), item[0][3].casefold()),
        ):
            ws3.append([birim_val, tur_val, marka_val, model_val, adet])
        ws3.append(["TOPLAM", "", "", "", sum(birim_counts.values())])
        self._bold_row(ws3, ws3.max_row)

        ws4 = wb.create_sheet("Marka-Model")
        ws4.append(["Rapor Tarihi", now_iso()])
        ws4.append([])
        ws4.append(["Marka", "Model", "Tur", "Adet"])

        brand_counts = Counter()
        for row in rows:
            marka_val = self._get_row_value(row, "marka")
            model_val = self._get_row_value(row, "model")
            tur_val = self._get_row_value(row, "tur")
            marka_key = (marka_val or "").strip() or "BOS"
            model_key = (model_val or "").strip() or "BOS"
            tur_key = (tur_val or "").strip() or "BOS"
            brand_counts[(marka_key, model_key, tur_key)] += 1

        for (marka_key, model_key, tur_key), adet in sorted(
            brand_counts.items(), key=lambda item: (item[0][0].casefold(), item[0][1].casefold(), item[0][2].casefold())
        ):
            ws4.append([marka_key, model_key, tur_key, adet])
        ws4.append(["TOPLAM", "", "", sum(brand_counts.values())])
        self._bold_row(ws4, ws4.max_row)

        self._autosize_worksheet(ws)
        self._autosize_worksheet(ws2)
        self._autosize_worksheet(ws3)
        self._autosize_worksheet(ws4)

        wb.save(path)
        return True

    def export_zimmet_log_excel(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Zimmet geçmişi sadece admin kullanıcıya açıktır.")
            return

        if not Path(LOG_FILE).exists():
            messagebox.showwarning("Uyarı", "Log dosyası bulunamadı.")
            return
        kurum_adi = ""
        start_date = None
        end_date = None

        path = filedialog.asksaveasfilename(
            title="Zimmet Geçmişi Kaydet",
            defaultextension=".xlsx",
            filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
        )
        if not path:
            return

        rows = self._collect_zimmet_log_rows(start_date, end_date)

        if not rows:
            messagebox.showwarning("Uyarı", "Zimmet geçmişi kaydı bulunamadı.")
            return

        if not self._write_zimmet_log_excel(path, rows, kurum_adi, start_date, end_date):
            return
        write_log(self.current_user["username"], "EXPORT_ZIMMET_LOG_XLSX", "OK", f"path={path}; rows={len(rows)}")
        messagebox.showinfo("Bilgi", "Zimmet geçmişi Excel olarak kaydedildi.")

    def show_zimmet_log_preview(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "Zimmet geçmişi sadece admin kullanıcıya açıktır.")
            return

        if not Path(LOG_FILE).exists():
            messagebox.showwarning("Uyarı", "Log dosyası bulunamadı.")
            return

        kurum_adi = ""
        start_date = None
        end_date = None

        rows = self._collect_zimmet_log_rows(start_date, end_date)
        if not rows:
            messagebox.showwarning("Uyarı", "Zimmet geçmişi kaydı bulunamadı.")
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Zimmet Geçmişi Önizleme")
        dialog.geometry("1100x600")
        dialog.transient(self.root)
        dialog.grab_set()

        header_frame = ttk.Frame(dialog, padding=8)
        header_frame.pack(fill="x")
        ttk.Label(header_frame, text="Zimmet Geçmişi Önizleme", style="Title.TLabel").pack(anchor="w")

        search_row = ttk.Frame(header_frame)
        search_row.pack(fill="x", pady=(6, 0))
        ttk.Label(search_row, text="Ara:", style="Muted.TLabel").pack(side="left")
        search_var = tk.StringVar()
        search_entry = ttk.Entry(search_row, textvariable=search_var, width=40)
        search_entry.pack(side="left", padx=(6, 0))

        table_frame = ttk.Frame(dialog, padding=8)
        table_frame.pack(fill="both", expand=True)

        columns = (
            "Tarih",
            "Kullanıcı",
            "Islem",
            "Durum",
            "sicil_no",
            "seri_no",
            "Tür",
            "Marka",
            "Model",
            "Kullanıcı",
            "tckn",
            "birim",
            "notlar",
        )
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=16)
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, width=120, anchor="center")

        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        def fill_tree(filtered_rows):
            for item in tree.get_children():
                tree.delete(item)
            for ts, user, action, status, detail_map in filtered_rows:
                row_user, row_tckn, row_birim = self._get_zimmet_person_fields(detail_map, action)
                row_tur, row_marka, row_model = self._get_zimmet_asset_fields(detail_map)
                tree.insert(
                    "",
                    "end",
                    values=(
                        ts,
                        user,
                        action,
                        status,
                        detail_map.get("sicil_no", ""),
                        detail_map.get("seri_no", ""),
                        row_tur,
                        row_marka,
                        row_model,
                        row_user,
                        row_tckn,
                        row_birim,
                        detail_map.get("notlar", ""),
                    ),
                )

        def apply_search(*_):
            q = (search_var.get() or "").strip().casefold()
            if not q:
                fill_tree(rows)
                return
            filtered = []
            for ts, user, action, status, detail_map in rows:
                row_user, row_tckn, row_birim = self._get_zimmet_person_fields(detail_map, action)
                row_tur, row_marka, row_model = self._get_zimmet_asset_fields(detail_map)
                hay = " ".join([
                    ts, user, action, status,
                    str(detail_map.get("sicil_no", "")),
                    str(detail_map.get("seri_no", "")),
                    str(row_tur), str(row_marka), str(row_model),
                    str(row_user), str(row_tckn), str(row_birim),
                    str(detail_map.get("notlar", "")),
                ]).casefold()
                if q in hay:
                    filtered.append((ts, user, action, status, detail_map))
            fill_tree(filtered)

        fill_tree(rows)
        try:
            search_var.trace_add("write", apply_search)
        except AttributeError:
            search_var.trace("w", apply_search)

        btn_frame = ttk.Frame(dialog, padding=8)
        btn_frame.pack(fill="x")
        ttk.Label(btn_frame, text=f"Toplam: {len(rows)}", style="Muted.TLabel").pack(side="left")

        def on_save():
            path = filedialog.asksaveasfilename(
                title="Zimmet Geçmişi Kaydet",
                defaultextension=".xlsx",
                filetypes=[("Excel Dosyaları", "*.xlsx"), ("Tüm Dosyalar", "*.*")],
            )
            if not path:
                return
            if not self._write_zimmet_log_excel(path, rows, kurum_adi, start_date, end_date):
                return
            write_log(self.current_user["username"], "EXPORT_ZIMMET_LOG_XLSX", "OK", f"path={path}; rows={len(rows)}")
            messagebox.showinfo("Bilgi", "Zimmet geçmişi Excel olarak kaydedildi.")

        ttk.Button(btn_frame, text="Excel'e Kaydet", command=on_save, style="Report.TButton").pack(side="right")
        ttk.Button(btn_frame, text="Kapat", command=dialog.destroy, style="Soft.TButton").pack(side="right", padx=(0, 8))

    def _collect_zimmet_log_rows(self, start_date, end_date):
        def parse_log_line(line: str):
            parts = [p.strip() for p in line.split(" | ") if p.strip()]
            if not parts:
                return None
            ts = parts[0]
            action = ""
            user = ""
            status = ""
            detail = ""
            for part in parts[1:]:
                if part.startswith("user="):
                    user = part.split("=", 1)[1]
                elif part.startswith("action="):
                    action = part.split("=", 1)[1].strip().upper()
                elif part.startswith("status="):
                    status = part.split("=", 1)[1]
                elif part.startswith("detail="):
                    detail = part.split("=", 1)[1]
            if action not in ("ZIMMET_VER", "ZIMMET_IADE_AL"):
                return None
            detail_map = {}
            if detail:
                for token in detail.split(";"):
                    token = token.strip()
                    if not token or "=" not in token:
                        continue
                    k, v = token.split("=", 1)
                    detail_map[k.strip()] = v.strip()
            return ts, user, action, status, detail_map

        rows = []
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                parsed = parse_log_line(line.strip())
                if parsed:
                    ts, user, action, status, detail_map = parsed
                    if start_date or end_date:
                        try:
                            row_date = datetime.strptime(ts.split(" ")[0], "%Y-%m-%d").date()
                        except ValueError:
                            continue
                        if start_date and row_date < start_date:
                            continue
                        if end_date and row_date > end_date:
                            continue
                    rows.append(parsed)
        return rows

    def _get_zimmet_person_fields(self, detail_map, action: str):
        action = (action or "").strip().upper()
        if action == "ZIMMET_IADE_AL":
            row_user = detail_map.get("iade_kullanici") or detail_map.get("kullanici") or detail_map.get("iade_eden") or ""
            row_tckn = detail_map.get("iade_tckn") or detail_map.get("tckn") or ""
            row_birim = detail_map.get("iade_birim") or detail_map.get("birim") or ""
        else:
            row_user = detail_map.get("kullanici") or detail_map.get("iade_kullanici") or detail_map.get("iade_eden") or ""
            row_tckn = detail_map.get("tckn") or detail_map.get("iade_tckn") or ""
            row_birim = detail_map.get("birim") or detail_map.get("iade_birim") or ""
        return row_user, row_tckn, row_birim

    def _get_zimmet_asset_fields(self, detail_map):
        row_tur = detail_map.get("tur", "")
        row_marka = detail_map.get("marka", "")
        row_model = detail_map.get("model", "")
        if row_tur and row_marka and row_model:
            return row_tur, row_marka, row_model

        where_parts = []
        params = []
        sicil_no = (detail_map.get("sicil_no") or "").strip()
        seri_no = (detail_map.get("seri_no") or "").strip()
        if sicil_no:
            where_parts.append("sicil_no = ?")
            params.append(sicil_no)
        if seri_no:
            where_parts.append("seri_no = ?")
            params.append(seri_no)
        if not where_parts:
            return row_tur, row_marka, row_model

        try:
            row = self.conn.execute(
                f"SELECT tur, marka, model FROM bilgisayar WHERE {' OR '.join(where_parts)} ORDER BY id DESC LIMIT 1",
                tuple(params),
            ).fetchone()
        except sqlite3.Error:
            row = None

        if row:
            row_tur = row_tur or row["tur"] or ""
            row_marka = row_marka or row["marka"] or ""
            row_model = row_model or row["model"] or ""
        return row_tur, row_marka, row_model

    def _write_zimmet_log_excel(self, path, rows, kurum_adi, start_date, end_date):
        try:
            from openpyxl import Workbook
        except ImportError:
            messagebox.showerror("Hata", "Excel için openpyxl gerekli. Kurulum: pip install openpyxl")
            return False

        wb = Workbook()
        ws = wb.active
        ws.title = "Zimmet Geçmişi"
        if kurum_adi:
            ws.append(["Kurum", kurum_adi])
        if start_date or end_date:
            start_label = start_date.isoformat() if start_date else "-"
            end_label = end_date.isoformat() if end_date else "-"
            ws.append(["Tarih Araligi", f"{start_label} - {end_label}"])
        ws.append(["Rapor Tarihi", now_iso()])
        ws.append([])
        headers = [
            "Tarih",
            "Kullanıcı",
            "Islem",
            "Durum",
            "sicil_no",
            "seri_no",
            "Tür",
            "Marka",
            "Model",
            "Kullanıcı",
            "tckn",
            "birim",
            "notlar",
        ]
        ws.append(headers)
        for ts, user, action, status, detail_map in rows:
            row_user, row_tckn, row_birim = self._get_zimmet_person_fields(detail_map, action)
            row_tur, row_marka, row_model = self._get_zimmet_asset_fields(detail_map)
            ws.append([
                ts,
                user,
                action,
                status,
                detail_map.get("sicil_no", ""),
                detail_map.get("seri_no", ""),
                row_tur,
                row_marka,
                row_model,
                row_user,
                row_tckn,
                row_birim,
                detail_map.get("notlar", ""),
            ])

        wb.save(path)
        return True

    def import_data(self):
        if self.current_user.get("role") != "admin":
            messagebox.showerror("Yetki", "İçe aktarma sadece admin kullanıcıya açıktır.")
            return

        path = filedialog.askopenfilename(
            title="CSV veya Excel Sec",
            filetypes=[
                ("Desteklenen Dosyalar", "*.csv *.xlsx"),
                ("CSV Dosyaları", "*.csv"),
                ("Excel Dosyaları", "*.xlsx"),
                ("Tüm Dosyalar", "*.*"),
            ],
        )
        if not path:
            return

        ext = Path(path).suffix.lower()
        try:
            if ext == ".csv":
                rows = self._read_csv_rows(path)
            elif ext == ".xlsx":
                rows = self._read_xlsx_rows(path)
            else:
                messagebox.showerror("Hata", "Sadece .csv veya .xlsx desteklenir.")
                return
        except Exception as e:
            messagebox.showerror("Hata", f"Dosya okunamadı:\n{e}")
            return

        if not rows:
            messagebox.showwarning("Uyarı", "İçe aktarılacak satır bulunamadı.")
            return

        inserted, updated, invalid = 0, 0, 0
        failed_rows = []
        ts = now_iso()

        for i, data in enumerate(rows, start=2):
            ok, reason = self._validate_import_row(data)
            if not ok:
                invalid += 1
                failed_rows.append(self._failed_row_payload(i, data, reason))
                continue

            existing_id, conflict_reason = self._resolve_existing_id(data)
            if conflict_reason:
                invalid += 1
                failed_rows.append(self._failed_row_payload(i, data, conflict_reason))
                continue

            try:
                if existing_id is None:
                    self._insert_record(data, ts)
                    inserted += 1
                else:
                    self._update_record(existing_id, data, ts)
                    updated += 1
            except sqlite3.IntegrityError as e:
                invalid += 1
                failed_rows.append(self._failed_row_payload(i, data, f"Veritabanı çakışma: {e}"))

        self.conn.commit()
        self._refresh_data()
        write_log(
            self.current_user["username"],
            "IMPORT_DATA",
            "OK",
            f"path={path}; inserted={inserted}; updated={updated}; invalid={invalid}",
        )

        messagebox.showinfo(
            "Bilgi",
            f"İçe aktarma tamamlandi.\nEklenen: {inserted}\nGüncellenen: {updated}\nGeçersiz: {invalid}"
        )

        if failed_rows and messagebox.askyesno("Bilgi", "Geçersiz satırları CSV olarak kaydetmek ister misiniz?"):
            self._export_failed_rows(failed_rows)

    def _read_csv_rows(self, path):
        encodings = ["utf-8-sig", "utf-8", "cp1254"]
        for enc in encodings:
            try:
                rows = []
                with open(path, "r", encoding=enc, newline="") as f:
                    sample = f.read(2048)
                    f.seek(0)
                    try:
                        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
                        delimiter = dialect.delimiter
                    except csv.Error:
                        delimiter = ";" if sample.count(";") >= sample.count(",") else ","

                    reader = csv.DictReader(f, delimiter=delimiter)
                    for r in reader:
                        data = self._normalize_import_row(r)
                        if data:
                            rows.append(data)
                return rows
            except UnicodeDecodeError:
                continue

        raise RuntimeError("CSV kodlaması okunamadı (utf-8-sig, utf-8, cp1254 denendi).")

    def _read_xlsx_rows(self, path):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise RuntimeError("Excel için openpyxl gerekli. Kurulum: pip install openpyxl")

        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb.active
            it = ws.iter_rows(values_only=True)
            headers = next(it, None)
            if not headers:
                return []

            headers = [str(h).strip() if h is not None else "" for h in headers]
            rows = []
            for row in it:
                raw = {headers[i]: row[i] for i in range(min(len(headers), len(row)))}
                data = self._normalize_import_row(raw)
                if data:
                    rows.append(data)
            return rows
        finally:
            wb.close()

    def _normalize_header_key(self, key):
        s = "" if key is None else str(key).strip().replace("\ufeff", "")
        s = s.lower()

        tr_map = str.maketrans({
            "ı": "i", "İ": "i",
            "ş": "s", "Ş": "s",
            "ğ": "g", "Ğ": "g",
            "ü": "u", "Ü": "u",
            "ö": "o", "Ö": "o",
            "ç": "c", "Ç": "c",
        })
        s = s.translate(tr_map)
        s = unicodedata.normalize("NFKD", s)
        s = "".join(ch for ch in s if not unicodedata.combining(ch))
        s = s.replace("_", " ").replace("-", " ")
        s = " ".join(s.split())
        return s

    def _normalize_import_row(self, raw):
        key_map = {
            "sicil no": "sicil_no",
            "sicil": "sicil_no",
            "tur": "tur",
            "marka": "marka",
            "model": "model",
            "seri no": "seri_no",
           
            
            "durum": "durum",
            "gelis tarih": "gelis_tarih",
            
            "islemci": "islemci",
            "bellek": "bellek",
            "hdd kapasite": "hdd_kapasite",
            "ssd kapasite": "ssd_kapasite",
            "olcu birimi": "olcu_birimi",
            "fiyat": "fiyat",
            "saglama sekli": "saglama_sekli",
            "pc adi": "pc_adi",
            "birim": "birim",
            "kullanici": "kullanici",
            "tckn": "tckn",
            "tc kimlik no": "tckn",
            "tc no": "tckn",
            "notlar": "notlar",
        }

        out = {}
        for k, v in raw.items():
            norm_k = self._normalize_header_key(k)
            target = key_map.get(norm_k)
            if target:
                out[target] = "" if v is None else str(v).strip()

        if out and not any(v for v in out.values()):
            return {}

        if "gelis_tarih" in out and out["gelis_tarih"]:
            val = out["gelis_tarih"]
            parsed = None
            for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%Y"):
                try:
                    parsed = datetime.strptime(val, fmt)
                    break
                except ValueError:
                    pass
            if parsed is None:
                try:
                    parsed = datetime.fromisoformat(val)
                except ValueError:
                    parsed = None
            if parsed:
                out["gelis_tarih"] = parsed.strftime("%Y-%m-%d")

        return out

    def _resolve_existing_id(self, data):
        row_dem = self.conn.execute(
            "SELECT id FROM bilgisayar WHERE sicil_no = ?",
            (data["sicil_no"],),
        ).fetchone()
        row_ser = self.conn.execute(
            "SELECT id FROM bilgisayar WHERE seri_no = ?",
            (data["seri_no"],),
        ).fetchone()

        id_dem = row_dem["id"] if row_dem else None
        id_ser = row_ser["id"] if row_ser else None

        if id_dem and id_ser and id_dem != id_ser:
            return None, "Sicil No ve Seri No farkli kayıtlara ait."
        return (id_dem or id_ser), None

    def _validate_import_row(self, data):
        for f in REQUIRED_FIELDS:
            if not data.get(f):
                return False, f"Zorunlu alan eksik: {f}"

        if not self._validate_date(data.get("gelis_tarih", "")):
            return False, "Geliş tarihi YYYY-AA-GG formatında olmalı."

        tckn = (data.get("tckn") or "").strip()
        if tckn and not self._is_valid_tckn(tckn):
            return False, "TCKN 11 haneli sayı olmalıdır."

        seri_no = (data.get("seri_no") or "").strip()
        if not self._is_valid_seri_no(seri_no):
            return False, "Seri No en az 3, en fazla 50 karakter olmalı ve yalnızca harf/sayı, boşluk ve -_/ . içermelidir."

        return True, None

    def _failed_row_payload(self, row_no, data, reason):
        return {
            "satir_no": row_no,
            "hata": reason,
            "sicil_no": data.get("sicil_no", ""),
            "tur": data.get("tur", ""),
            "marka": data.get("marka", ""),
            "model": data.get("model", ""),
            "seri_no": data.get("seri_no", ""),
            
            "durum": data.get("durum", ""),
            "gelis_tarih": data.get("gelis_tarih", ""),
            
            "islemci": data.get("islemci", ""),
            "bellek": data.get("bellek", ""),
            "hdd_kapasite": data.get("hdd_kapasite", ""),
            "ssd_kapasite": data.get("ssd_kapasite", ""),
            "olcu_birimi": data.get("olcu_birimi", ""),
            "fiyat": data.get("fiyat", ""),
            "saglama_sekli": data.get("saglama_sekli", ""),
            "pc_adi": data.get("pc_adi", ""),
            "birim": data.get("birim", ""),
            "kullanici": data.get("kullanici", ""),
            "tckn": data.get("tckn", ""),
            "notlar": data.get("notlar", ""),
        }

    def _export_failed_rows(self, failed_rows):
        save_path = filedialog.asksaveasfilename(
            title="Hatalı Satırları Kaydet",
            defaultextension=".csv",
            filetypes=[("CSV Dosyaları", "*.csv"), ("Tüm Dosyalar", "*.*")],
        )
        if not save_path:
            return

        headers = [
            "satir_no",
            "hata",
            "sicil_no",
            "tur",
            "marka",
            "model",
            "seri_no",
            
            "durum",
            "gelis_tarih",
            
            "islemci",
            "bellek",
            "hdd_kapasite",
            "ssd_kapasite",
            "olcu_birimi",
            "fiyat",
            "saglama_sekli",
            "pc_adi",
            "birim",
            "kullanici",
            "tckn",
            "notlar",

        ]
        with open(save_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=headers, delimiter=";")
            writer.writeheader()
            writer.writerows(failed_rows)

        messagebox.showinfo("Bilgi", "Hatalı satırlar kaydedildi.")

    def on_close(self):
        if self.search_after_id:
            self.root.after_cancel(self.search_after_id)
            self.search_after_id = None
        self.conn.close()
        self.root.destroy()


def main():
    _resolve_db_paths()
    ensure_auth_db()
    while True:
        root = tk.Tk()
        root.withdraw()

        login = LoginDialog(root)
        root.wait_window(login)

        if not login.result:
            root.destroy()
            return

        app = EnvanterApp(root, login.result)
        root.update_idletasks()
        root.deiconify()
        root.lift()
        root.focus_force()
        root.mainloop()

        if app.exit_requested:
            break
        if not app.logout_requested:
            break


if __name__ == "__main__":
    main()
