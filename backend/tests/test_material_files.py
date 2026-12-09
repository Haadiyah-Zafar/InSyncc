"""Material upload checks and the storage client (issue #27). No services needed."""

import hashlib

import httpx
import pytest
from app.services.material_files import (
    RejectedFile,
    check_file,
    default_title,
    safe_file_name,
)
from app.services.material_storage import (
    MAX_BYTES,
    ObjectMissing,
    StorageUnavailable,
)
from storagesupport import PDF_BYTES, SUPABASE_URL, FakeStorage, docx_bytes


@pytest.mark.parametrize(
    "name, content, content_type",
    [
        ("notes.md", b"# Loops\n", "text/markdown"),
        ("notes.markdown", b"# Loops\n", "text/markdown"),
        ("notes.txt", "caf\u00e9".encode(), "text/plain"),
        ("Slides.PDF", PDF_BYTES, "application/pdf"),
        (
            "unit.docx",
            docx_bytes(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    ],
)
def test_approved_types_are_accepted(name, content, content_type):
    checked = check_file(name, content)
    assert checked.content_type == content_type
    assert checked.sha256 == hashlib.sha256(content).hexdigest()
    assert checked.size == len(content)


@pytest.mark.parametrize(
    "name, content, code",
    [
        ("tool.exe", b"MZ", "unsupported_file_type"),
        ("noextension", b"text", "unsupported_file_type"),
        ("sheet.xlsx", docx_bytes(), "unsupported_file_type"),
        ("empty.md", b"", "empty_file"),
        ("fake.pdf", b"not a pdf", "file_content_mismatch"),
        ("fake.docx", b"PK\x03\x04 broken", "file_content_mismatch"),
        ("other.docx", PDF_BYTES, "file_content_mismatch"),
        ("binary.txt", b"abc\x00def", "file_content_mismatch"),
        ("latin1.md", "caf\u00e9".encode("latin-1"), "file_content_mismatch"),
    ],
)
def test_other_files_are_refused_with_a_reason(name, content, code):
    with pytest.raises(RejectedFile) as refused:
        check_file(name, content)
    assert refused.value.code == code
    assert refused.value.message  # shown to the teacher


def test_ten_megabytes_is_the_limit():
    assert check_file("big.txt", b"a" * MAX_BYTES).size == MAX_BYTES
    with pytest.raises(RejectedFile) as refused:
        check_file("big.txt", b"a" * (MAX_BYTES + 1))
    assert refused.value.code == "file_too_large"


@pytest.mark.parametrize(
    "original, safe",
    [
        ("Loops Notes.md", "Loops_Notes.md"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\me\\week 1.PDF", "week_1.pdf"),
        ("caf\u00e9 notes.md", "cafe_notes.md"),
        ("...", "material"),
        ("", "material"),
    ],
)
def test_file_names_are_made_safe_for_storage(original, safe):
    assert safe_file_name(original) == safe


def test_default_title_comes_from_the_file_name():
    assert default_title("week_1-loops.md") == "week 1 loops"
    assert default_title(".md") == "Material"


def test_storage_client_round_trip_and_bucket_setup():
    fake = FakeStorage()
    storage = fake.client()
    storage.upload("c/t/h/a.md", b"hello", "text/markdown")
    assert fake.buckets["materials"]["public"] is False
    assert fake.buckets["materials"]["file_size_limit"] == MAX_BYTES
    assert storage.download("c/t/h/a.md") == b"hello"
    link = storage.signed_link("c/t/h/a.md", "a.md")
    assert link.expires_in == 300
    assert link.url.startswith(f"{SUPABASE_URL}/storage/v1/object/sign/materials/")
    assert "download=a.md" in link.url
    storage.delete("c/t/h/a.md")
    with pytest.raises(ObjectMissing):
        storage.download("c/t/h/a.md")
    # The bucket is checked once per process.
    assert [c for c in fake.calls if "bucket" in c] == [
        "GET /bucket/materials",
        "POST /bucket",
    ]


def test_storage_errors_never_carry_response_details():
    fake = FakeStorage(available=False)
    with pytest.raises(StorageUnavailable) as failed:
        fake.client().upload("a/b/c/d.md", b"x", "text/markdown")
    assert failed.value.reason == "bucket_503"

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("secret details")

    from app.services.material_storage import MaterialStorage

    storage = MaterialStorage(
        SUPABASE_URL, "k", http=httpx.Client(transport=httpx.MockTransport(broken))
    )
    with pytest.raises(StorageUnavailable) as failed:
        storage.download("a")
    assert failed.value.reason == "ConnectError"
    assert "secret" not in str(failed.value)
