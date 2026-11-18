import pytest

from backend.services.upload_validation import sanitize_filename


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("report.PDF", "report.pdf"),
        ("my file (final).txt", "my_file_final.txt"),
        (".pdf", "document.pdf"),
        (None, "document"),
        ("C:\\Users\\me\\doc.json", "doc.json"),
        ("../../secret/../application form.pdf", "application_form.pdf"),
    ],
)
def test_sanitize_filename_removes_paths_and_unsafe_characters(raw, expected):
    assert sanitize_filename(raw) == expected