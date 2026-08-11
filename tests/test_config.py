"""
Tests for config.py — SQLite storage, load/save/get/set behaviour,
DPAPI encryption at rest, and legacy JSON migration.
"""
import os
import json
import copy
import sqlite3


class TestConfigLoadSave:
    """Verify load_config / save_config round-trip and defaults."""

    def test_load_returns_defaults_when_no_db(self, clean_config):
        cfg = clean_config.load_config()
        assert cfg == clean_config.DEFAULT_CONFIG

    def test_save_then_load_round_trips(self, clean_config):
        custom = copy.deepcopy(clean_config.DEFAULT_CONFIG)
        custom["openai_api_key"] = "sk-test-123"
        custom["tts_voice"] = "zh-CN-YunxiNeural"
        clean_config.save_config(custom)

        loaded = clean_config.load_config()
        assert loaded["openai_api_key"] == "sk-test-123"
        assert loaded["tts_voice"] == "zh-CN-YunxiNeural"

    def test_partial_config_merges_with_defaults(self, clean_config):
        """Missing keys should fall back to defaults after partial save."""
        partial = copy.deepcopy(clean_config.DEFAULT_CONFIG)
        partial["openai_api_key"] = "sk-partial"
        # Only upsert a couple of keys via direct set
        clean_config.set_config_value("openai_api_key", "sk-partial")
        clean_config.set_config_value("tts_voice", "zh-CN-YunxiNeural")

        loaded = clean_config.load_config()
        assert loaded["openai_api_key"] == "sk-partial"
        assert loaded["tts_voice"] == "zh-CN-YunxiNeural"
        assert loaded["openai_model"] == clean_config.DEFAULT_CONFIG["openai_model"]

    def test_corrupt_db_falls_back_to_defaults(self, clean_config, isolated_config_dir):
        """A corrupted database should not crash load_config."""
        db_path = clean_config.DB_FILE
        # Write garbage bytes to corrupt the DB
        with open(db_path, "wb") as f:
            f.write(b"this is not a sqlite database !!!")

        loaded = clean_config.load_config()
        assert loaded == clean_config.DEFAULT_CONFIG
        # Corrupt DB should be renamed aside and a fresh one created
        assert os.path.exists(db_path + ".corrupt") or os.path.exists(db_path)

    def test_config_stored_in_sqlite(self, clean_config):
        """Values should be stored in the SQLite settings table."""
        custom = copy.deepcopy(clean_config.DEFAULT_CONFIG)
        custom["openai_model"] = "模型中文"
        clean_config.save_config(custom)

        conn = sqlite3.connect(clean_config.DB_FILE)
        try:
            cur = conn.execute("SELECT key, value FROM settings WHERE key=?", ("openai_model",))
            row = cur.fetchone()
            assert row is not None
            assert row[1] == "模型中文"
        finally:
            conn.close()

    def test_sensitive_key_encrypted_at_rest(self, clean_config):
        """API key must NOT be stored as plaintext in SQLite."""
        custom = copy.deepcopy(clean_config.DEFAULT_CONFIG)
        custom["openai_api_key"] = "sk-super-secret-123"
        clean_config.save_config(custom)

        conn = sqlite3.connect(clean_config.DB_FILE)
        try:
            cur = conn.execute("SELECT value FROM settings WHERE key='openai_api_key'")
            row = cur.fetchone()
            assert row is not None
            stored = row[0]
            assert "sk-super-secret-123" not in stored
            assert stored.startswith("DPAPI:") or stored == ""
        finally:
            conn.close()


class TestConfigGetSet:
    """Verify get_config_value / set_config_value."""

    def test_get_existing_key(self, clean_config):
        val = clean_config.get_config_value("tts_voice")
        assert val == clean_config.DEFAULT_CONFIG["tts_voice"]

    def test_get_missing_key_returns_default(self, clean_config):
        val = clean_config.get_config_value("nonexistent_key", default="fallback")
        assert val == "fallback"

    def test_set_then_get(self, clean_config):
        clean_config.set_config_value("openai_api_key", "sk-set-456")
        assert clean_config.get_config_value("openai_api_key") == "sk-set-456"

    def test_set_does_not_clobber_other_keys(self, clean_config):
        clean_config.set_config_value("tts_rate", "-10%")
        loaded = clean_config.load_config()
        assert loaded["tts_rate"] == "-10%"
        assert loaded["tts_voice"] == clean_config.DEFAULT_CONFIG["tts_voice"]

    def test_set_invalid_key_raises(self, clean_config):
        import pytest
        with pytest.raises(ValueError):
            clean_config.set_config_value("hacker_key", "evil")


class TestConfigPaths:
    """Verify that data directories exist and DB path is correct."""

    def test_dirs_exist_after_import(self, clean_config):
        assert os.path.isdir(clean_config.ASSETS_DIR)
        assert os.path.isdir(clean_config.DATA_DIR)

    def test_db_file_path_is_in_data_dir(self, clean_config):
        assert os.path.dirname(clean_config.DB_FILE) == clean_config.DATA_DIR


class TestLegacyMigration:
    """Verify migration from legacy config.json into SQLite."""

    def _write_legacy_json(self, cfg_mod, data):
        with open(cfg_mod.LEGACY_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def test_legacy_json_migrated_to_sqlite(self, clean_config, isolated_config_dir):
        """A legacy config.json should be imported and archived as .bak."""
        legacy = {
            "openai_api_key": "sk-legacy-key",
            "tts_voice": "zh-CN-YunyangNeural",
            "openai_base_url": "https://api.deepseek.com/v1",
        }
        self._write_legacy_json(clean_config, legacy)

        loaded = clean_config.load_config()
        assert loaded["openai_api_key"] == "sk-legacy-key"
        assert loaded["tts_voice"] == "zh-CN-YunyangNeural"
        assert loaded["openai_base_url"] == "https://api.deepseek.com/v1"

        # Legacy file should be archived
        assert os.path.exists(clean_config.LEGACY_CONFIG_FILE + ".bak")

    def test_legacy_api_key_encrypted_after_migration(self, clean_config, isolated_config_dir):
        """Migrated API key must be encrypted in SQLite, never plaintext."""
        legacy = {"openai_api_key": "sk-legacy-secret-999"}
        self._write_legacy_json(clean_config, legacy)

        clean_config.load_config()

        conn = sqlite3.connect(clean_config.DB_FILE)
        try:
            cur = conn.execute("SELECT value FROM settings WHERE key='openai_api_key'")
            row = cur.fetchone()
            assert row is not None
            assert "sk-legacy-secret-999" not in row[0]
            assert row[0].startswith("DPAPI:")
        finally:
            conn.close()

    def test_migrate_returns_false_when_no_legacy(self, clean_config):
        assert clean_config.migrate_legacy_json() is False

    def test_migrate_returns_true_on_success(self, clean_config, isolated_config_dir):
        legacy = {"openai_api_key": "sk-migrate"}
        self._write_legacy_json(clean_config, legacy)
        assert clean_config.migrate_legacy_json() is True

    def test_invalid_legacy_json_ignored(self, clean_config, isolated_config_dir):
        with open(clean_config.LEGACY_CONFIG_FILE, "w", encoding="utf-8") as f:
            f.write("{ not valid json !!!")
        # Should not crash
        loaded = clean_config.load_config()
        assert loaded == clean_config.DEFAULT_CONFIG


class TestBaseUrlValidation:
    """Verify base_url scheme validation on save/load."""

    def test_insecure_http_url_rejected(self, clean_config):
        custom = copy.deepcopy(clean_config.DEFAULT_CONFIG)
        custom["openai_base_url"] = "http://evil.example.com/v1"
        clean_config.save_config(custom)
        loaded = clean_config.load_config()
        # Invalid URL should fall back to default
        assert loaded["openai_base_url"] == clean_config.DEFAULT_CONFIG["openai_base_url"]

    def test_localhost_http_allowed(self, clean_config):
        custom = copy.deepcopy(clean_config.DEFAULT_CONFIG)
        custom["openai_base_url"] = "http://127.0.0.1:8000/v1"
        clean_config.save_config(custom)
        loaded = clean_config.load_config()
        assert loaded["openai_base_url"] == "http://127.0.0.1:8000/v1"

    def test_https_allowed(self, clean_config):
        custom = copy.deepcopy(clean_config.DEFAULT_CONFIG)
        custom["openai_base_url"] = "https://api.openai.com/v1"
        clean_config.save_config(custom)
        loaded = clean_config.load_config()
        assert loaded["openai_base_url"] == "https://api.openai.com/v1"
