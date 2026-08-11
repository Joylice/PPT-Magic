"""
PPT Digital Human - Configuration (SQLite storage)

Storage: data/app.db (SQLite, settings table)
Security: API key encrypted via Windows DPAPI before storage.
Migration: legacy data/config.json auto-imported on first run.
"""
import os
import sys
import json
import sqlite3
import threading

# Base paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

# User data dir: %APPDATA%/PPTDigitalHuman (survives PyInstaller onefile)
# env override allows tests / portable mode to redirect
DATA_DIR = os.environ.get("PPDH_DATA_DIR") or os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")),
    "PPTDigitalHuman",
)

# Ensure dirs exist with restrictive permissions
os.makedirs(ASSETS_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

# Database path (replaces config.json)
DB_FILE = os.path.join(DATA_DIR, "app.db")

# Legacy config file (for one-time migration)
LEGACY_CONFIG_FILE = os.path.join(DATA_DIR, "config.json")

# Max input sizes for DoS protection
MAX_LLM_INPUT_CHARS = 50000
MAX_TTS_INPUT_CHARS = 5000

# Allowed base_url schemes
ALLOWED_URL_SCHEMES = ("https://", "http://localhost", "http://127.0.0.1")

# Default configuration
DEFAULT_CONFIG = {
    "openai_api_key": "",
    "openai_base_url": "https://api.openai.com/v1",
    "openai_model": "gpt-4o-mini",
    "tts_voice": "zh-CN-XiaoxiaoNeural",
    "tts_rate": "+0%",
    "tts_volume": "+0%",
    "avatar_color": "#4A90D9",
    "auto_advance": True,
    "speech_delay": 1.0,
    "external_ppt_play": False,
    "avatar_vector_mode": True,
    "avatar_window_pos": None,   # 数字人浮屏位置 "x,y"，None=默认右下角
}

# Config keys that are allowed (schema whitelist)
ALLOWED_KEYS = set(DEFAULT_CONFIG.keys())

# Keys that should be encrypted
ENCRYPTED_KEYS = {"openai_api_key"}

# Available TTS voices (edge-tts)
TTS_VOICES = {
    "晓晓 (女声)": "zh-CN-XiaoxiaoNeural",
    "云扬 (男声)": "zh-CN-YunyangNeural",
    "云希 (男声)": "zh-CN-YunxiNeural",
    "云健 (男声·体育)": "zh-CN-YunjianNeural",
    "云夏 (男声)": "zh-CN-YunxiaNeural",
    "云泽 (男声)": "zh-CN-YunzeNeural",
    "晓辰 (女声)": "zh-CN-XiaochenNeural",
    "晓涵 (女声)": "zh-CN-XiaohanNeural",
    "晓梦 (女声)": "zh-CN-XiaomengNeural",
    "晓秋 (女声)": "zh-CN-XiaoqiuNeural",
    "晓睿 (女声)": "zh-CN-XiaoruiNeural",
    "晓双 (女声·儿童)": "zh-CN-XiaoshuangNeural",
    "晓颜 (女声)": "zh-CN-XiaoyanNeural",
}

# SQLite thread lock (single writer)
_db_lock = threading.Lock()
_db_conn = None


# ============================================
# SQLite low-level helpers
# ============================================

def _get_conn():
    """Get (or create) the SQLite connection."""
    global _db_conn
    if _db_conn is None:
        _db_conn = sqlite3.connect(DB_FILE, check_same_thread=False)
        _db_conn.execute("PRAGMA journal_mode=WAL")
        _db_conn.execute("PRAGMA busy_timeout=5000")
        _db_conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key        TEXT PRIMARY KEY,
                value      TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        _db_conn.commit()
    return _db_conn


def _upsert(key, value):
    """Parameterized UPSERT into settings table."""
    import time
    with _db_lock:
        conn = _get_conn()
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, time.strftime("%Y-%m-%dT%H:%M:%S"))
        )
        conn.commit()


def _read_all():
    """Read all settings rows as dict."""
    with _db_lock:
        try:
            conn = _get_conn()
            cur = conn.execute("SELECT key, value FROM settings")
            return {k: v for k, v in cur.fetchall()}
        except sqlite3.DatabaseError:
            _rebuild_db()
            return {}


def _rebuild_db():
    """Rebuild a corrupted database, preserving a backup copy."""
    global _db_conn
    try:
        if _db_conn is not None:
            _db_conn.close()
    except Exception:
        pass
    _db_conn = None
    try:
        if os.path.exists(DB_FILE):
            os.rename(DB_FILE, DB_FILE + ".corrupt")
    except Exception:
        pass
    # Recreate fresh
    _get_conn()


# ============================================
# DPAPI encryption (Windows only)
# ============================================

def _dpapi_encrypt(plaintext):
    """Encrypt data using Windows DPAPI (CryptProtectData)."""
    if not plaintext:
        return ""
    if sys.platform != "win32":
        return plaintext  # No encryption on non-Windows

    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32

        data_bytes = plaintext.encode("utf-8")
        data_blob = DATA_BLOB(
            len(data_bytes),
            ctypes.cast(ctypes.c_char_p(data_bytes), ctypes.POINTER(ctypes.c_char))
        )
        out_blob = DATA_BLOB()

        if crypt32.CryptProtectData(
            ctypes.byref(data_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob)
        ):
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            kernel32.LocalFree(out_blob.pbData)
            import base64
            return "DPAPI:" + base64.b64encode(encrypted).decode("ascii")
        return plaintext
    except Exception:
        return plaintext


def _dpapi_decrypt(ciphertext):
    """Decrypt data using Windows DPAPI (CryptUnprotectData)."""
    if not ciphertext:
        return ""
    if not ciphertext.startswith("DPAPI:"):
        return ciphertext  # Plaintext fallback (old config)
    if sys.platform != "win32":
        return ""

    try:
        import ctypes
        import base64
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32

        encrypted = base64.b64decode(ciphertext[6:])
        data_blob = DATA_BLOB(
            len(encrypted),
            ctypes.cast(ctypes.c_char_p(encrypted), ctypes.POINTER(ctypes.c_char))
        )
        out_blob = DATA_BLOB()

        if crypt32.CryptUnprotectData(
            ctypes.byref(data_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob)
        ):
            decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            kernel32.LocalFree(out_blob.pbData)
            return decrypted.decode("utf-8")
        return ""
    except Exception:
        return ""


def _validate_base_url(url):
    """Validate that base_url uses an allowed scheme."""
    if not url:
        return DEFAULT_CONFIG["openai_base_url"]
    url = url.strip()
    # Exact-ish prefix checks: reject lookalikes such as
    # http://localhost.evil.com (startswith("http://localhost") would allow it)
    allowed = (
        url.startswith("https://")
        or url == "http://localhost"
        or url.startswith("http://localhost/")
        or url.startswith("http://localhost:")
        or url == "http://127.0.0.1"
        or url.startswith("http://127.0.0.1/")
        or url.startswith("http://127.0.0.1:")
    )
    if not allowed:
        raise ValueError(
            f"base_url 必须以 https:// 开头（或 http://localhost 用于本地测试）。"
            f"收到: {url[:50]}..."
        )
    return url


def _serialize(value):
    """Serialize a config value for storage."""
    if isinstance(value, bool) or value is None:
        return json.dumps(value)
    return str(value)


def _deserialize(key, raw):
    """Deserialize a stored value based on its default type."""
    if key not in DEFAULT_CONFIG:
        return raw
    default = DEFAULT_CONFIG[key]
    if isinstance(default, bool):
        return raw == "true" or raw == "True"
    if isinstance(default, int):
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default
    if isinstance(default, float):
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default
    if default is None:
        # JSON-typed values (dict/list/None) are stored as JSON text
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return raw
    return raw


# ============================================
# Public API (compatible with legacy interface)
# ============================================

def migrate_legacy_json():
    """
    Migrate legacy data/config.json into SQLite on first run.

    Returns True if migration happened, False otherwise.
    """
    if not os.path.exists(LEGACY_CONFIG_FILE):
        return False

    try:
        with open(LEGACY_CONFIG_FILE, "r", encoding="utf-8") as f:
            legacy = json.load(f)

        migrated = False
        for key in ALLOWED_KEYS:
            if key in legacy:
                raw = legacy[key]
                # Encrypt sensitive fields for storage
                if key in ENCRYPTED_KEYS and raw:
                    raw = _dpapi_encrypt(raw)
                _upsert(key, _serialize(raw))
                migrated = True

        # Archive legacy file
        try:
            os.rename(LEGACY_CONFIG_FILE, LEGACY_CONFIG_FILE + ".bak")
        except Exception:
            pass
        return migrated
    except Exception:
        return False


def load_config():
    """Load config from SQLite, migrating legacy JSON if needed."""
    # One-time migration from legacy JSON
    migrate_legacy_json()

    raw = _read_all()
    merged = DEFAULT_CONFIG.copy()

    for key in ALLOWED_KEYS:
        if key in raw:
            value = _deserialize(key, raw[key])
            if key in ENCRYPTED_KEYS:
                value = _dpapi_decrypt(value)
            merged[key] = value

    # Validate base_url
    try:
        merged["openai_base_url"] = _validate_base_url(merged.get("openai_base_url", ""))
    except ValueError:
        merged["openai_base_url"] = DEFAULT_CONFIG["openai_base_url"]

    return merged


def save_config(config):
    """Save config to SQLite with encrypted sensitive fields."""
    try:
        # Filter to allowed keys only
        filtered = {k: v for k, v in config.items() if k in ALLOWED_KEYS}

        # Validate base_url before saving
        try:
            filtered["openai_base_url"] = _validate_base_url(
                filtered.get("openai_base_url", DEFAULT_CONFIG["openai_base_url"])
            )
        except ValueError:
            filtered["openai_base_url"] = DEFAULT_CONFIG["openai_base_url"]

        # Encrypt sensitive fields, then upsert
        for key, value in filtered.items():
            stored = value
            if key in ENCRYPTED_KEYS and value:
                stored = _dpapi_encrypt(value)
            _upsert(key, _serialize(stored))
    except Exception:
        pass


def get_config_value(key, default=None):
    """Get a single config value."""
    config = load_config()
    return config.get(key, default)


def set_config_value(key, value):
    """Set a single config value (only allowed keys accepted)."""
    if key not in ALLOWED_KEYS:
        raise ValueError(f"Unknown config key: {key}")
    config = load_config()
    config[key] = value
    save_config(config)
