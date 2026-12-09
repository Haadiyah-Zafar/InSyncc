"""An in-memory stand-in for the Supabase Storage API (issue #27 tests).

It answers the calls ``MaterialStorage`` makes, so routine tests need no running
Storage service. ``available = False`` simulates an outage. The live check
against the local Supabase stack is separate (``backend/README.md``).
"""

import json
from dataclasses import dataclass, field
from urllib.parse import unquote

import httpx
from app.services.material_storage import MaterialStorage

SUPABASE_URL = "http://supabase.test"
SERVICE_KEY = "test-service-role-key"
PREFIX = "/storage/v1"


@dataclass
class FakeStorage:
    available: bool = True
    buckets: dict[str, dict] = field(default_factory=dict)
    objects: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {SERVICE_KEY}"
        path = unquote(request.url.path.removeprefix(PREFIX))
        self.calls.append(f"{request.method} {path}")
        if not self.available:
            return httpx.Response(503)
        if request.method == "GET" and path.startswith("/bucket/"):
            name = path.removeprefix("/bucket/")
            return httpx.Response(200 if name in self.buckets else 404, json={})
        if request.method == "POST" and path == "/bucket":
            body = json.loads(request.content)
            self.buckets[body["id"]] = body
            return httpx.Response(200, json={"name": body["id"]})
        if request.method == "POST" and path.startswith("/object/sign/"):
            key = path.removeprefix("/object/sign/")
            if key not in self.objects:
                return httpx.Response(400, json={"error": "not_found"})
            body = json.loads(request.content)
            return httpx.Response(
                200,
                json={"signedURL": f"/object/sign/{key}?token=t{body['expiresIn']}"},
            )
        if request.method == "POST" and path.startswith("/object/"):
            key = path.removeprefix("/object/")
            self.objects[key] = (request.content, request.headers["content-type"])
            return httpx.Response(200, json={"Key": key})
        if request.method == "GET" and path.startswith("/object/authenticated/"):
            key = path.removeprefix("/object/authenticated/")
            if key not in self.objects:
                return httpx.Response(400, json={"error": "not_found"})
            return httpx.Response(200, content=self.objects[key][0])
        if request.method == "DELETE" and path.startswith("/object/"):
            bucket = path.removeprefix("/object/")
            for prefix in json.loads(request.content)["prefixes"]:
                self.objects.pop(f"{bucket}/{prefix}", None)
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    def client(self) -> MaterialStorage:
        http = httpx.Client(transport=httpx.MockTransport(self.handler))
        return MaterialStorage(SUPABASE_URL, SERVICE_KEY, http=http)

    def stored(self, file_path: str) -> bytes | None:
        item = self.objects.get(f"materials/{file_path}")
        return None if item is None else item[0]


def docx_bytes(text: str = "Hello") -> bytes:
    """A minimal but well-formed DOCX package."""
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
            'package/2006/content-types"/>',
        )
        package.writestr(
            "word/document.xml",
            f'<?xml version="1.0"?><document><body><p>{text}</p></body></document>',
        )
    return buffer.getvalue()


PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
