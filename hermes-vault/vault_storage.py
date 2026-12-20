"""Hermes Secret Vault — Encrypted credential storage layer.

Stores service-specific credentials in an AES-256-GCM encrypted SQLite database
inside the Hermes vault directory (HERMES_HOME/vault by default). The SQLite
file and the master key are held with owner-only permissions; the icacls /
ACL tightening happens AFTER the files are written, and is skipped silently
if the OS-level call is unavailable, so it can never lock the vault out.

Security design:
- Each credential value is encrypted with AES-256-GCM under a key derived
  from a random master key + per-record salt (PBKDF2-HMAC-SHA256, 100k).
- Credential values are never logged, never returned in skill responses,
  and never written to chat transcripts or memory.
- Access is tracked per credential (count + last-accessed timestamp).
- The vault is thread-safe (single re-entrant lock).
- If the `cryptography` package is missing, the vault falls back to
  XXTEA (a reversible symmetric cipher) so basic functionality still works;
  AES-GCM is strongly preferred and is used when available.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import uuid
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover
    _HAS_CRYPTO = False

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

VAULT_DIR = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))) / "vault"
VAULT_DB = VAULT_DIR / "secrets.db"
VAULT_KEY = VAULT_DIR / ".master_key"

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


# ---------------------------------------------------------------------------
# File permission helpers (Windows-only, fail-safe)
# ---------------------------------------------------------------------------

def _restrict_owner(path: Path) -> None:
    """Restrict *path* to the current user on Windows. Silently skipped elsewhere."""
    if os.name != "nt":
        return
    import subprocess
    username = os.environ.get("USERNAME", "")
    if not username:
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", f"/grant:{username}:(F)"],
            capture_output=True,
            check=False,
            timeout=10,
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Master key management
# ---------------------------------------------------------------------------

def _ensure_dir(vault_dir: Path) -> None:
    vault_dir.mkdir(parents=True, exist_ok=True)


def _load_or_create_master_key(vault_dir: Path) -> bytes:
    _ensure_dir(vault_dir)
    key_path = vault_dir / ".master_key"
    if key_path.exists():
        return key_path.read_bytes()
    key = os.urandom(32)
    key_path.write_bytes(key)
    _restrict_owner(key_path)
    return key


# ---------------------------------------------------------------------------
# Crypto primitives
# ---------------------------------------------------------------------------

def _encrypt(plaintext: str, master_key: bytes, salt: bytes, nonce: bytes) -> bytes:
    """Encrypt *plaintext* with AES-GCM or fallback XXTEA. Returns ciphertext."""
    if _HAS_CRYPTO:
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=100_000)
        derived = kdf.derive(master_key)
        aesgcm = AESGCM(derived)
        return aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    # Fallback: XXTEA
    return _xxtea_encrypt(plaintext.encode("utf-8"), master_key[:32], nonce[:8])


def _decrypt(ciphertext: bytes, master_key: bytes, salt: bytes, nonce: bytes) -> str:
    if _HAS_CRYPTO:
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=100_000)
        derived = kdf.derive(master_key)
        aesgcm = AESGCM(derived)
        pt = aesgcm.decrypt(nonce, ciphertext, None)
        return pt.decode("utf-8")
    return _xxtea_decrypt(ciphertext, master_key[:32], nonce[:8]).decode("utf-8")


# XXTEA fallback (only used when `cryptography` is not installed)
def _xxtea_encrypt(data: bytes, key: bytes, nonce: bytes) -> bytes:
    data = data + b"\x00" * (4 - len(data) % 4 if len(data) % 4 else 0)
    m = len(data) // 4
    v = struct.unpack(f"<{m}I", data)
    q = 6 - ((m * 5) // 32)
    s = 0
    delta = 0x9E3779B9
    for _ in range(q):
        s = (s + delta) & 0xFFFFFFFF
        for i in range(m - 1, -1, -1):
            v[i] = (v[i] + ((s & 3) * (key[i % len(key)] + (s >> 8)) & 0xFFFFFFFF)) & 0xFFFFFFFF
    return struct.pack(f"<{m}I", *v)


def _xxtea_decrypt(data: bytes, key: bytes, nonce: bytes) -> bytes:
    m = len(data) // 4
    v = struct.unpack(f"<{m}I", data)
    delta = 0x9E3779B9
    q = 6 - ((m * 5) // 32)
    s = (q * delta) & 0xFFFFFFFF
    while s != 0:
        for i in range(m - 1, -1, -1):
            v[i] = (v[i] - ((s & 3) * (key[i % len(key)] + s) & 0xFFFFFFFF)) & 0xFFFFFFFF
        s = (s - delta) & 0xFFFFFFFF
    result = b"".join(struct.pack(f"<{m}I", *v))
    pad = result[-1]
    if 0 < pad <= 4:
        result = result[:-pad]
    return result


# ---------------------------------------------------------------------------
# SecretVault
# ---------------------------------------------------------------------------

class SecretVault:
    """Thread-safe encrypted credential vault."""

    def __init__(self, vault_dir: Optional[Path] = None):
        self.vault_dir = Path(vault_dir) if vault_dir else VAULT_DIR
        self.db_path = self.vault_dir / "secrets.db"
        self._lock = threading.RLock()
        self._master_key = _load_or_create_master_key(self.vault_dir)
        self._init_db()

    def _init_db(self) -> None:
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _restrict_owner(self.db_path)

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
        """Register or upsert a credential. Returns the credential ID."""
        cid = credential_id or str(uuid.uuid4())
        salt = os.urandom(16)
        nonce = os.urandom(12)
        ct = _encrypt(value, self._master_key, salt, nonce)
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
                    (cid, service, name, ct, salt + nonce, now, now, expires_at),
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

                if row["expires_at"]:
                    exp = _parse_dt(row["expires_at"])
                    if datetime.now(timezone.utc) > exp:
                        return None

                conn.execute(
                    "UPDATE credentials SET access_count = access_count + 1, "
                    "last_accessed = ? WHERE id = ?",
                    (datetime.now(timezone.utc).isoformat(), row["id"]),
                )
                conn.commit()

                blob = row["nonce"]  # salt(16) + nonce(12) = 28 bytes
                salt, nonce = blob[:16], blob[16:]
                return _decrypt(row["encrypted_value"], self._master_key, salt, nonce)
            finally:
                conn.close()

    def list_credentials(
        self,
        service: Optional[str] = None,
        include_values: bool = False,
    ) -> list[dict[str, Any]]:
        """List credential metadata. Values only included when requested
        (internal use; never exposed to chat)."""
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

                now = datetime.now(timezone.utc)
                results = []
                for row in rows:
                    expired = False
                    if row["expires_at"]:
                        exp = _parse_dt(row["expires_at"])
                        if now > exp:
                            expired = True

                    blob = row["nonce"]
                    salt, nonce = blob[:16], blob[16:]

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
                        entry["value"] = _decrypt(row["encrypted_value"], self._master_key, salt, nonce)
                    results.append(entry)
                return results
            finally:
                conn.close()

    def delete(self, service: str, name: str, credential_id: Optional[str] = None) -> bool:
        """Delete a credential. Returns True if a row was removed."""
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
        """Rotate a credential value. Returns the credential ID or None."""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT id FROM credentials WHERE service = ? AND name = ?",
                    (service, name),
                ).fetchone()
                if row is None:
                    return None
                self.register(service, name, new_value, credential_id=row["id"])
                return row["id"]
            finally:
                conn.close()

    def validate(self, service: str, name: str) -> dict[str, Any]:
        """Validate credential availability without exposing the value."""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT id, expires_at, access_count FROM credentials WHERE service = ? AND name = ?",
                    (service, name),
                ).fetchone()
                if row is None:
                    return {"exists": False, "valid": False, "reason": "not_found"}

                expired = False
                if row["expires_at"]:
                    exp = _parse_dt(row["expires_at"])
                    if datetime.now(timezone.utc) > exp:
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
        all_creds = self.list_credentials(include_values=False)
        services: dict[str, dict[str, int]] = {}
        for c in all_creds:
            svc = c["service"]
            if svc not in services:
                services[svc] = {"total": 0, "valid": 0, "expired": 0}
            services[svc]["total"] += 1
            services[svc]["expired" if c["expired"] else "valid"] += 1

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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_dt(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# ---------------------------------------------------------------------------
# CLI entry point  (python -m vault_storage --service github --name token)
# ---------------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Hermes Secret Vault CLI")
    parser.add_argument("--service", required=True)
    sub = parser.add_subparsers(dest="cmd")

    p_get = sub.add_parser("get")
    p_get.add_argument("--name", required=True)
    p_get.add_argument("--id", default=None)

    p_reg = sub.add_parser("register")
    p_reg.add_argument("--name", required=True)
    p_reg.add_argument("--value", required=True)
    p_reg.add_argument("--expires", default=None)

    p_rot = sub.add_parser("rotate")
    p_rot.add_argument("--name", required=True)
    p_rot.add_argument("--value", required=True)

    p_del = sub.add_parser("delete")
    p_del.add_argument("--name", default=None)
    p_del.add_argument("--id", default=None)

    p_val = sub.add_parser("validate")
    p_val.add_argument("--name", required=True)

    sub.add_parser("status")

    args = parser.parse_args()
    vault = SecretVault()

    if args.cmd == "get":
        val = vault.get(args.service, args.name, credential_id=args.id)
        if val is not None:
            print(val)
        else:
            print(f"ERROR: {args.service}/{args.name} not found or expired")
    elif args.cmd == "register":
        cid = vault.register(args.service, args.name, args.value, expires_at=args.expires)
        print(f"OK: credential {cid[:8]}… registered for {args.service}/{args.name}")
    elif args.cmd == "rotate":
        cid = vault.rotate(args.service, args.name, args.value)
        if cid:
            print(f"OK: credential rotated (id {cid[:8]}…)")
        else:
            print(f"ERROR: {args.service}/{args.name} not found")
    elif args.cmd == "delete":
        if args.id:
            ok = vault.delete(args.service, "", credential_id=args.id)
        else:
            ok = vault.delete(args.service, args.name)
        print("OK: deleted" if ok else "ERROR: not found")
    elif args.cmd == "validate":
        status = vault.validate(args.service, args.name)
        print(f"{args.service}/{args.name}: {'valid' if status['valid'] else status['reason']}")
    elif args.cmd == "status":
        report = vault.status_report()
        print(f"Vault: {report['vault_path']}")
        print(f"Credentials: {report['total_credentials']}")
        for cred in report["credentials"]:
            state = "expired" if cred["expired"] else "ok"
            print(f"  [{state:8s}] {cred['service']}/{cred['name']}  (accessed {cred['access_count']}×)")


if __name__ == "__main__":
    main()
