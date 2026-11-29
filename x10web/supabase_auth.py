"""Validate Supabase access tokens without exposing a service-role credential."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
import threading
import time
from urllib.parse import urlparse
import uuid

import requests


@dataclass(frozen=True)
class SupabaseUser:
    sub: str
    email: str
    display_name: str
    avatar_url: str
    expires: float


class SupabaseAuth:
    """Use the Auth `/user` endpoint as the source of truth for bearer tokens.

    This works with both legacy HS256 and asymmetric signing keys. Successful
    checks are cached briefly; secrets and raw tokens are never persisted.
    """

    def __init__(self, url: str = "", publishable_key: str = "", *, timeout: float = 6.0):
        self.url = self._valid_url(url)
        self.publishable_key = str(publishable_key or "").strip()
        self.timeout = max(1.0, float(timeout))
        self._cache: dict[str, tuple[float, SupabaseUser]] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> "SupabaseAuth":
        return cls(
            os.getenv("SUPABASE_URL", ""),
            os.getenv("SUPABASE_PUBLISHABLE_KEY", "") or os.getenv("SUPABASE_ANON_KEY", ""),
        )

    @staticmethod
    def _valid_url(value: str) -> str:
        raw = str(value or "").strip().rstrip("/")
        if not raw:
            return ""
        parsed = urlparse(raw)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("SUPABASE_URL must be an HTTPS origin")
        return f"https://{parsed.netloc}"

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.publishable_key)

    def public_config(self) -> dict:
        return {
            "supabase_enabled": self.enabled,
            "supabase_url": self.url if self.enabled else "",
            "supabase_publishable_key": self.publishable_key if self.enabled else "",
        }

    def verify(self, token: str) -> SupabaseUser:
        raw = str(token or "").strip()
        if not self.enabled or not raw or len(raw) > 8192 or raw.count(".") != 2:
            raise PermissionError("Phiên Supabase không hợp lệ")
        digest = hashlib.sha256(raw.encode()).hexdigest()
        now = time.time()
        with self._lock:
            cached = self._cache.get(digest)
            if cached and cached[0] > now:
                return cached[1]
        try:
            response = requests.get(
                f"{self.url}/auth/v1/user",
                headers={"apikey": self.publishable_key, "Authorization": f"Bearer {raw}"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise PermissionError("Không kết nối được dịch vụ xác thực Supabase") from exc
        if response.status_code != 200:
            raise PermissionError("Phiên đăng nhập đã hết hạn hoặc không hợp lệ")
        payload = response.json() if response.content else {}
        sub = str(payload.get("id") or "").strip()
        try:
            uuid.UUID(sub)
        except (ValueError, AttributeError) as exc:
            raise PermissionError("Định danh Supabase không hợp lệ") from exc
        email = str(payload.get("email") or "").strip().lower()
        metadata = payload.get("user_metadata") if isinstance(payload.get("user_metadata"), dict) else {}
        expires = now + 300
        user = SupabaseUser(
            sub=sub,
            email=email,
            display_name=str(metadata.get("full_name") or metadata.get("name") or email.split("@")[0] or "X10").strip()[:60],
            avatar_url=str(metadata.get("avatar_url") or metadata.get("picture") or "").strip()[:500],
            expires=expires,
        )
        with self._lock:
            self._cache[digest] = (now + 60, user)
            if len(self._cache) > 512:
                self._cache = {key: value for key, value in self._cache.items() if value[0] > now}
        return user

