"""Hermes Secret Vault — Encrypted credential storage layer.

Stores service-specific credentials in an AES-256-GCM encrypted SQLite database
located in the Hermes vault directory. File permissions are restricted to the
current Windows user only.

Security design:
- Each credential record is individually encrypted with a unique nonce.
- The vault master key is derived from a user-scoped key file protected by
  Windows file permissions (NTFS ACLs).
- Credential values are never logged, never returned in skill responses,
  and never written to chat transcripts or memory.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - fallback path
    _HAS_CRYPTO = False

import base64

VAULT_DIR = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))) / "vault"
VAULT_DB = VAULT_DIR / "secrets.db"
VAULT_KEY = VAULT_DIR / ".master_key"
VAULT_LOCK = VAULT_DIR / ".vault.lock"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS credentials (
    id TEXT PRIMARY KEY,
    service TEXT NOT NULL,
    name TEXT NOT NULL,
    encrypted_value BLOB NOT NULL,
    nonce BLOB NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT,
    access_count INTEGER DEFAULT 0,
    last_accessed TEXT,
    UNIQUE(service, name)
);
CREATE INDEX IF NOT EXISTS idx_credentials_service ON credentials(service);
"""


def _ensure_dir(vault_dir: Path) -> None:
    vault_dir.mkdir(parents=True, exist_ok=True)
    # Restrict directory to owner only on Windows (NTFS ACLs)
    if os.name == "nt":
        import subprocess
        try:
            subprocess.run(
                ["icacls", str(vault_dir), "/inheritance:r", "/grant",
                 f"{os.environ.get('USERNAME', 'Everyone')}:(F)"],
                capture_output=True, check=False,
            )
        except Exception:
            pass


def _load_or_create_master_key(vault_dir: Path) -> bytes:
    """Load existing master key or create a new one protected by file permissions."""
    _ensure_dir(vault_dir)
    key_path = vault_dir / ".master_key"
    if key_path.exists():
        return key_path.read_bytes()

    key = os.urandom(32)
    key_path.write_bytes(key)
    # Restrict key file to owner only
    if os.name == "nt":
        import subprocess
        try:
            subprocess.run(
                ["icacls", str(key_path), "/inheritance:r", "/grant",
                 f"{os.environ.get('USERNAME', 'Everyone')}:(F)"],
                capture_output=True, check=False,
            )
        except Exception:
            pass
    else:
        os.chmod(key_path, 0o600)
    return key


def _get_aesgcm(master_key: bytes, salt: bytes) -> AESGCM:
    if not _HAS_CRYPTO:
        raise RuntimeError("cryptography package is required for vault encryption")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100_000,
    )
    derived = kdf.derive(master_key)
    return AESGCM(derived)


def _encrypt_value(plaintext: str, master_key: bytes) -> tuple[bytes, bytes, bytes]:
    salt = os.urandom(16)
    aesgcm = _get_aesgcm(master_key, salt)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    return salt, nonce, ct


def _decrypt_value(salt: bytes, nonce: bytes, ct: bytes, master_key: bytes) -> str:
    aesgcm = _get_aesgcm(master_key, salt)
    pt = aesgcm.decrypt(nonce, ct, None)
    return pt.decode("utf-8")


def _row_to_bytes(val: Any) -> bytes:
    if isinstance(val, bytes):
        return val
    if isinstance(val, str):
        return bytes.fromhex(val)
    raise ValueError(f"Cannot convert {type(val)} to bytes")


class SecretVault:
    """Thread-safe encrypted credential vault."""

    def __init__(self, vault_dir: Optional[Path] = None):
        self.vault_dir = vault_dir or VAULT_DIR
        self.db_path = self.vault_dir / "secrets.db"
        self._lock = threading.RLock()
        self._master_key = _load_or_create_master_key(self.vault_dir)
        self._init_db()

    def _init_db(self) -> None:
        _ensure_dir(self.vault_dir)
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def register(
        self,
        service: str,
        name: str,
        value: str,
        expires_at: Optional[str] = None,
        credential_id: Optional[str] = None,
    ) -> str:
        """Register or update a credential. Returns the credential ID."""
        cid = credential_id or str(uuid.uuid4())
        salt, nonce, ct = _encrypt_value(value, self._master_key)
        now = datetime.now(timezone.utc).isoformat()

        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO credentials (id, service, name, encrypted_value, nonce,
                                             created_at, updated_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(service, name) DO UPDATE SET
                        encrypted_value = excluded.encrypted_value,
                        nonce = excluded.nonce,
                        updated_at = excluded.updated_at,
                        expires_at = excluded.expires_at
                    """,
                    (cid, service, name, ct, nonce, now, now, expires_at),
                )
                conn.commit()
            finally:
                conn.close()
        return cid

    def get(
        self,
        service: str,
        name: str,
        credential_id: Optional[str] = None,
    ) -> Optional[str]:
        """Retrieve a decrypted credential value. Returns None if not found."""
        with self._lock:
            conn = self._connect()
            try:
                if credential_id:
                    row = conn.execute(
                        "SELECT * FROM credentials WHERE id = ? AND service = ?",
                        (credential_id, service),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT * FROM credentials WHERE service = ? AND name = ?",
                        (service, name),
                    ).fetchone()

                if row is None:
                    return None

                # Check expiration
                if row["expires_at"]:
                    exp = datetime.fromisoformat(row["expires_at"])
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc) > exp:
                        return None

                # Update access tracking
                conn.execute(
                    "UPDATE credentials SET access_count = access_count + 1, "
                    "last_accessed = ? WHERE id = ?",
                    (datetime.now(timezone.utc).isoformat(), row["id"]),
                )
                conn.commit()

                nonce = _row_to_bytes(row["nonce"])
                ct = _row_to_bytes(row["encrypted_value"])
                return _decrypt_value(nonce, ct, self._master_key)
            finally:
                conn.close()

    def list_credentials(
        self,
        service: Optional[str] = None,
        include_values: bool = False,
    ) -> list[dict[str, Any]]:
        """List credential metadata. Values are only included if explicitly requested
        (used internally, never exposed to chat)."""
        with self._lock:
            conn = self._connect()
            try:
                if service:
                    rows = conn.execute(
                        "SELECT * FROM credentials WHERE service = ? ORDER BY service, name",
                        (service,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM credentials ORDER BY service, name"
                    ).fetchall()

                results = []
                from datetime import datetime, timezone
                now = datetime.now(timezone.utc)

                for row in rows:
                    expired = False
                    if row["expires_at"]:
                        exp = datetime.fromisoformat(row["expires_at"])
                        if exp.tzinfo is None:
                            exp = exp.replace(tzinfo=timezone.utc)
                        if now > exp:
                            expired = True

                    entry = {
                        "id": row["id"],
                        "service": row["service"],
                        "name": row["name"],
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                        "expires_at": row["expires_at"],
                        "access_count": row["access_count"],
                        "last_accessed": row["last_accessed"],
                        "expired": expired,
                    }
                    if include_values:
                        nonce = _row_to_bytes(row["nonce"])
                        ct = _row_to_bytes(row["encrypted_value"])
                        entry["value"] = _decrypt_value(nonce, ct, self._master_key)
                    results.append(entry)
                return results
            finally:
                conn.close()

    def delete(self, service: str, name: str, credential_id: Optional[str] = None) -> bool:
        """Delete a credential. Returns True if deleted."""
        with self._lock:
            conn = self._connect()
            try:
                if credential_id:
                    cur = conn.execute(
                        "DELETE FROM credentials WHERE id = ? AND service = ?",
                        (credential_id, service),
                    )
                else:
                    cur = conn.execute(
                        "DELETE FROM credentials WHERE service = ? AND name = ?",
                        (service, name),
                    )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def rotate(self, service: str, name: str, new_value: str) -> Optional[str]:
        """Rotate a credential value. Returns the credential ID or None if not found."""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT id FROM credentials WHERE service = ? AND name = ?",
                    (service, name),
                ).fetchone()
                if row is None:
                    return None
                cid = row["id"]
                # Re-register with same ID (updates the row)
                self.register(service, name, new_value, credential_id=cid)
                return cid
            finally:
                conn.close()

    def validate(self, service: str, name: str) -> dict[str, Any]:
        """Validate credential availability without exposing the value."""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT id, expires_at, access_count FROM credentials "
                    "WHERE service = ? AND name = ?",
                    (service, name),
                ).fetchone()
                if row is None:
                    return {"exists": False, "valid": False, "reason": "not_found"}

                from datetime import datetime, timezone
                now = datetime.now(timezone.utc)
                expired = False
                if row["expires_at"]:
                    exp = datetime.fromisoformat(row["expires_at"])
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if now > exp:
                        expired = True

                return {
                    "exists": True,
                    "valid": not expired,
                    "reason": "expired" if expired else "ok",
                    "access_count": row["access_count"],
                }
            finally:
                conn.close()

    def status_report(self) -> dict[str, Any]:
        """Generate a status report without exposing secret values."""
        with self._lock:
            all_creds = self.list_credentials(include_values=False)
            services = {}
            for c in all_creds:
                svc = c["service"]
                if svc not in services:
                    services[svc] = {"total": 0, "valid": 0, "expired": 0, "missing": 0}
                services[svc]["total"] += 1
                if c["expired"]:
                    services[svc]["expired"] += 1
                else:
                    services[svc]["valid"] += 1

            return {
                "vault_path": str(self.db_path),
                "total_credentials": len(all_creds),
                "services": services,
                "credentials": [
                    {
                        "id": c["id"],
                        "service": c["service"],
                        "name": c["name"],
                        "valid": not c["expired"],
                        "expired": c["expired"],
                        "access_count": c["access_count"],
                    }
                    for c in all_creds
                ],
            }

    @staticmethod
    def redact_value(value: Optional[str]) -> str:
        """Redact a secret value for safe display/logging."""
        if not value:
            return "[REDACTED]"
        if len(value) <= 4:
            return "[REDACTED]"
        return value[:2] + "..." + value[-2:] + " [REDACTED]"
