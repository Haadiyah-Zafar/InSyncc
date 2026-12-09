"""Material files in Supabase Storage (issue #27; P0-07 S4, approved 3 Nov 2026).

Files live in the private ``materials`` bucket. Only the backend talks to
Storage, with the service-role key, which never leaves the server. Students and
teachers download through short-lived signed links that the API hands out after
its own access check, so the bucket needs no public access or Storage policies.

The bucket is created on first use (private, 10 MB limit, approved types only)
so a fresh local stack or hosted project needs no manual step. Errors never
include response bodies or the key; callers see :class:`StorageUnavailable`.
"""

import threading
from dataclasses import dataclass
from urllib.parse import quote

import httpx

BUCKET = "materials"
MAX_BYTES = 10 * 1024 * 1024  # P0-07 S5
SIGNED_URL_SECONDS = 300
MIME_TYPES = (
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/markdown",
    "text/plain",
)


class StorageUnavailable(RuntimeError):
    """Storage could not complete the request. ``reason`` is safe to log."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ObjectMissing(StorageUnavailable):
    def __init__(self) -> None:
        super().__init__("object_missing")


@dataclass(frozen=True)
class SignedLink:
    url: str
    expires_in: int


class MaterialStorage:
    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        *,
        http: httpx.Client | None = None,
        timeout_s: float = 30.0,
    ):
        self._base = supabase_url.rstrip("/") + "/storage/v1"
        self._public_base = self._base
        self._http = http or httpx.Client(timeout=timeout_s)
        self._headers = {
            "Authorization": f"Bearer {service_role_key}",
            "apikey": service_role_key,
        }
        self._bucket_ready = False
        self._lock = threading.Lock()

    def close(self) -> None:
        self._http.close()

    # --- bucket -------------------------------------------------------------

    def ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        with self._lock:
            if self._bucket_ready:
                return
            found = self._request("GET", f"/bucket/{BUCKET}")
            if found.status_code != 200:
                created = self._request(
                    "POST",
                    "/bucket",
                    json={
                        "id": BUCKET,
                        "name": BUCKET,
                        "public": False,
                        "file_size_limit": MAX_BYTES,
                        "allowed_mime_types": list(MIME_TYPES),
                    },
                )
                # 409/400 "already exists": another process created it first.
                if created.status_code not in (200, 201, 400, 409):
                    raise StorageUnavailable(f"bucket_{created.status_code}")
            self._bucket_ready = True

    # --- objects ------------------------------------------------------------

    def upload(self, path: str, content: bytes, content_type: str) -> None:
        self.ensure_bucket()
        response = self._request(
            "POST",
            f"/object/{BUCKET}/{_quote(path)}",
            content=content,
            headers={"Content-Type": content_type, "x-upsert": "true"},
        )
        if response.status_code not in (200, 201):
            raise StorageUnavailable(f"upload_{response.status_code}")

    def download(self, path: str) -> bytes:
        response = self._request(
            "GET", f"/object/authenticated/{BUCKET}/{_quote(path)}"
        )
        if response.status_code in (400, 404):
            raise ObjectMissing()
        if response.status_code != 200:
            raise StorageUnavailable(f"download_{response.status_code}")
        return response.content

    def delete(self, path: str) -> None:
        response = self._request(
            "DELETE", f"/object/{BUCKET}", json={"prefixes": [path]}
        )
        if response.status_code not in (200, 204, 404):
            raise StorageUnavailable(f"delete_{response.status_code}")

    def signed_link(self, path: str, file_name: str) -> SignedLink:
        response = self._request(
            "POST",
            f"/object/sign/{BUCKET}/{_quote(path)}",
            json={"expiresIn": SIGNED_URL_SECONDS},
        )
        if response.status_code in (400, 404):
            raise ObjectMissing()
        if response.status_code != 200:
            raise StorageUnavailable(f"sign_{response.status_code}")
        signed = response.json().get("signedURL") or response.json().get("signedUrl")
        if not isinstance(signed, str):
            raise StorageUnavailable("sign_malformed")
        separator = "&" if "?" in signed else "?"
        url = f"{self._public_base}{signed}{separator}download={quote(file_name)}"
        return SignedLink(url=url, expires_in=SIGNED_URL_SECONDS)

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        headers = {**self._headers, **kwargs.pop("headers", {})}
        try:
            return self._http.request(
                method, self._base + path, headers=headers, **kwargs
            )
        except httpx.HTTPError as error:
            raise StorageUnavailable(type(error).__name__) from None


def _quote(path: str) -> str:
    return quote(path, safe="/")
