"""
Core shared utilities.

Centralizes helpers that were previously duplicated across modules:
- _sanitize_error: error-message sanitization (API keys, file paths, length)
- LIBREOFFICE_CANDIDATES: common LibreOffice install locations

Security: sanitization must stay aggressive - never leak API keys or
absolute paths into user-visible messages.
"""
import re

# Common LibreOffice install locations
LIBREOFFICE_CANDIDATES = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    r"D:\Program Files\LibreOffice\program\soffice.exe",
    r"D:\Program Files (x86)\LibreOffice\program\soffice.exe",
)


def _sanitize_error(err, max_len=200):
    """Remove sensitive details from error messages.

    Masks API keys (sk-..., Bearer ..., "api key ..."), masks Windows
    absolute paths, and truncates the message to max_len characters.
    """
    msg = str(err)
    # Mask API keys
    for prefix in ("sk-", "Bearer ", "api key"):
        if prefix.lower() in msg.lower():
            idx = msg.lower().find(prefix.lower())
            # Mask everything after the prefix
            msg = msg[:idx] + "[REDACTED]"
    # Mask file paths
    msg = re.sub(r'[A-Za-z]:\\[^\s<>"\']+', '[PATH]', msg)
    return msg[:max_len]
