import pytest

from app.schemas import OcrExtractionResult
from app.services.ocr import OCRService


def parse_lines(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> dict:
    line_items = [{"text": line, "confidence": 0.98} for line in lines]
    monkeypatch.setattr(
        OCRService,
        "extract_text_lines",
        staticmethod(lambda file_bytes, filename: (line_items, "test")),
    )
    return OCRService.parse_document_fields(b"", "certificate.png")


def test_mongodb_rag_certificate_maps_recipient_title_issuer_and_date(monkeypatch):
    fields = parse_lines(
        monkeypatch,
        [
            "Credly",
            "MongoDB",
            "Building RAG Apps Using MongoDB",
            "ISSUED TO",
            "Dhanu Shree",
            "ISSUED BY",
            "MongoDB",
            "DATE",
            "21 JUN 2025",
        ],
    )
    response_fields = OcrExtractionResult(**fields)

    assert response_fields.name == "Dhanu Shree"
    assert response_fields.name != "ISSUED TO"
    assert response_fields.cert_type == "Building RAG Apps Using MongoDB"
    assert response_fields.issuer == "MongoDB"
    assert response_fields.issue_date == "21 JUN 2025"


def test_linkedin_learning_inline_recipient_co_issuers_and_timestamp(monkeypatch):
    fields = parse_lines(
        monkeypatch,
        [
            "LinkedIn Learning",
            "Microsoft",
            "Career Essentials in Generative AI by Microsoft and LinkedIn",
            "Learning Path completed by Dhanu Shree",
            "Jul 12, 2026 at 08:15AM UTC • 4 hours 18 minutes",
        ],
    )

    assert fields["name"] == "Dhanu Shree"
    assert fields["name"] not in {"LinkedIn Learning", "Microsoft"}
    assert fields["issuer"] == "LinkedIn Learning; Microsoft"
    assert fields["cert_type"] == "Career Essentials in Generative AI"
    assert fields["issue_date"] == "Jul 12, 2026"
    assert fields["doc_type"] == "certificate"


def test_coursera_nptel_inline_recipient_and_iso_date(monkeypatch):
    fields = parse_lines(
        monkeypatch,
        [
            "NPTEL",
            "Coursera",
            "Programming, Data Structures and Algorithms",
            "This is to certify that Dr. Ananya Rao",
            "2025-06-21",
        ],
    )

    assert fields["name"] == "Ananya Rao"
    assert fields["issuer"] == "NPTEL; Coursera"
    assert fields["cert_type"] == "Programming, Data Structures and Algorithms"
    assert fields["issue_date"] == "2025-06-21"


def test_platform_headers_are_not_used_as_holder(monkeypatch):
    fields = parse_lines(
        monkeypatch,
        ["LinkedIn Learning", "Microsoft", "Coursera", "Credly", "AWS", "Google", "NPTEL"],
    )

    assert fields["name"] is None


def test_certificate_of_completion_title_and_us_date(monkeypatch):
    fields = parse_lines(
        monkeypatch,
        [
            "Certificate of Completion - Advanced Data Science",
            "recipient: Ananya Rao",
            "06/21/2025",
        ],
    )

    assert fields["name"] == "Ananya Rao"
    assert fields["cert_type"] == "Advanced Data Science"
    assert fields["issue_date"] == "06/21/2025"


@pytest.mark.parametrize(
    ("lines", "expected_name"),
    [
        (["AWARDED TO", "Dhanu Shree"], "Dhanu Shree"),
        (["The certificate was awarded to Riya Das"], "Riya Das"),
        (["A credential was presented to Eva Chen"], "Eva Chen"),
        (["Course earned by Akira Tanaka"], "Akira Tanaka"),
        (["This badge certifies that Maya Garcia"], "Maya Garcia"),
        (["recipient: Priya Sharma"], "Priya Sharma"),
        (["PRESENTED TO", "Dr. José García"], "José García"),
        (
            ["This is to certify that Prof. Ana María López has completed"],
            "Ana María López",
        ),
    ],
)
def test_common_recipient_layouts_extract_names(monkeypatch, lines, expected_name):
    fields = parse_lines(monkeypatch, lines)

    assert fields["name"] == expected_name


def test_split_recipient_name_and_certificate_in_title(monkeypatch):
    fields = parse_lines(
        monkeypatch,
        [
            "PRESENTED TO",
            "Dhanu",
            "Shree",
            "Certificate in Cloud Native Development",
        ],
    )

    assert fields["name"] == "Dhanu Shree"
    assert fields["cert_type"] == "Cloud Native Development"


def test_certified_by_header_extracts_institution(monkeypatch):
    fields = parse_lines(
        monkeypatch,
        ["AWARDED TO", "Dhanu Shree", "CERTIFIED BY", "MongoDB"],
    )

    assert fields["name"] == "Dhanu Shree"
    assert fields["issuer"] == "MongoDB"
