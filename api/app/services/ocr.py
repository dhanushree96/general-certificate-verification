from __future__ import annotations

import io
import logging
import os
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

logger = logging.getLogger("certverify")

_reader = None

_RECIPIENT_LABELS = (
    "holder name",
    "holder",
    "student name",
    "candidate name",
    "recipient",
    "name",
    "issued to",
    "presented to",
    "awarded to",
    "this is to certify that",
    "certify that",
)
_ISSUER_LABELS = (
    "issued by",
    "certified by",
    "issuer",
    "institution",
    "organization",
)
_DATE_LABELS = ("date", "date of issue", "issue date", "issued on", "awarded on")
_DOCUMENT_LABELS = _RECIPIENT_LABELS + _ISSUER_LABELS + _DATE_LABELS + (
    "course",
    "program",
    "credential",
    "certificate type",
    "discipline",
    "title",
    "credential id",
    "certificate number",
    "certificate no",
    "certificate id",
    "id number",
    "dob",
    "date of birth",
)
_INLINE_RECIPIENT_PATTERNS = (
    r"\b(?:completed|earned)\s+by\s+(.+)$",
    r"\b(?:awarded|presented)\s+to\s+(.+)$",
    r"\bcertifies\s+that\s+(.+)$",
    r"\bthis\s+is\s+to\s+certify\s+that\s+(.+)$",
    r"\bcertify\s+that\s+(.+)$",
    r"\brecipient\s*[:\-]\s*(.+)$",
)
_KNOWN_ORGANIZATIONS = (
    ("LinkedIn Learning", ("linkedin learning",)),
    ("Microsoft Learn", ("microsoft learn",)),
    ("Microsoft", ("microsoft",)),
    ("Amazon Web Services", ("amazon web services",)),
    ("AWS", ("aws",)),
    ("Google Cloud", ("google cloud",)),
    ("Google", ("google",)),
    ("Coursera", ("coursera",)),
    ("Credly", ("credly",)),
    ("MongoDB", ("mongodb",)),
    ("NPTEL", ("nptel",)),
    ("edX", ("edx",)),
    ("Udemy", ("udemy",)),
    ("IBM", ("ibm",)),
    ("Oracle", ("oracle",)),
    ("Cisco", ("cisco",)),
    ("Meta", ("meta",)),
    ("LinkedIn", ("linkedin",)),
)
_NAME_NOISE = {
    "academy",
    "achievement",
    "authority",
    "building",
    "certificate",
    "completion",
    "credential",
    "date",
    "department",
    "education",
    "government",
    "identification",
    "india",
    "issue",
    "issued",
    "number",
    "official",
    "record",
    "signature",
    "studies",
    "tax",
    "university",
    "using",
    "valid",
    "verified",
}


def _normalized_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", unaccented.casefold()).strip()


def _known_organization_names(value: str) -> List[str]:
    normalized = f" {_normalized_text(value)} "
    matches = [
        canonical
        for canonical, aliases in _KNOWN_ORGANIZATIONS
        if any(f" {_normalized_text(alias)} " in normalized for alias in aliases)
    ]
    for specific, generic in (
        ("LinkedIn Learning", "LinkedIn"),
        ("Microsoft Learn", "Microsoft"),
        ("Amazon Web Services", "AWS"),
        ("Google Cloud", "Google"),
    ):
        if specific in matches and generic in matches:
            matches.remove(generic)
    return matches


def _canonical_organization(value: str) -> str:
    normalized = _normalized_text(value)
    for canonical, aliases in _KNOWN_ORGANIZATIONS:
        if normalized in {_normalized_text(alias) for alias in aliases}:
            return canonical
    return value.strip(" \t.,:;-")


def _is_known_organization(value: str) -> bool:
    normalized = _normalized_text(value)
    return any(
        normalized == _normalized_text(alias)
        for _, aliases in _KNOWN_ORGANIZATIONS
        for alias in aliases
    )


def _split_issuer_values(value: str) -> List[str]:
    parts = re.split(r"\s+(?:and|&)\s+|[,;|/]+", value, flags=re.IGNORECASE)
    return [
        _canonical_organization(part.strip(" \t.,:;-"))
        for part in parts
        if part.strip(" \t.,:;-")
    ]


def _looks_like_organization(value: str) -> bool:
    if _known_organization_names(value):
        return True
    words = value.strip().split()
    if not 1 <= len(words) <= 6:
        return False
    if all(word[:1].isupper() for word in words):
        return True
    org_terms = {
        "academy",
        "college",
        "company",
        "corporation",
        "foundation",
        "inc",
        "institute",
        "limited",
        "ltd",
        "labs",
        "university",
    }
    return bool(org_terms.intersection(_normalized_text(value).split()))


def _merge_issuer_values(values: List[str]) -> Optional[str]:
    unique: List[str] = []
    normalized_values = set()
    for value in values:
        for part in _split_issuer_values(value):
            normalized = _normalized_text(part)
            if normalized and normalized not in normalized_values:
                normalized_values.add(normalized)
                unique.append(part)
    if "linkedin learning" in normalized_values:
        unique = [value for value in unique if _normalized_text(value) != "linkedin"]
    if "microsoft learn" in normalized_values:
        unique = [value for value in unique if _normalized_text(value) != "microsoft"]
    if "amazon web services" in normalized_values:
        unique = [value for value in unique if _normalized_text(value) != "aws"]
    if "google cloud" in normalized_values:
        unique = [value for value in unique if _normalized_text(value) != "google"]
    return "; ".join(unique) or None


def _is_label_only(line: str, labels: Tuple[str, ...] = _DOCUMENT_LABELS) -> bool:
    return _normalized_text(line) in {_normalized_text(label) for label in labels}


def _extract_labeled_value(line: str, labels: Tuple[str, ...]) -> Optional[str]:
    alternatives = "|".join(
        re.escape(label).replace(r"\ ", r"\s+") for label in sorted(labels, key=len, reverse=True)
    )
    match = re.match(
        rf"^\s*(?:{alternatives})(?=\s|[:\-]|$)\s*(?::|-)?\s*(.*?)\s*$",
        line,
        re.IGNORECASE,
    )
    return match.group(1).strip(" \t.,:;-") if match else None


def _clean_name_candidate(value: str) -> str:
    value = re.split(
        r"\b(?:has|who|for|upon|successfully|is\s+awarded|completed)\b",
        value,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    value = re.sub(
        r"^\s*(?:mr|mrs|ms|miss|mx|dr|prof|professor|sir|madam)\.?\s+",
        "",
        value,
        flags=re.IGNORECASE,
    )
    words = re.findall(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", value, flags=re.UNICODE)
    return " ".join(words).strip()


def _is_valid_name(value: str) -> bool:
    if not value or re.search(r"\d|https?://|@", value, re.IGNORECASE):
        return False
    normalized = _normalized_text(value)
    if not normalized or normalized in {_normalized_text(label) for label in _DOCUMENT_LABELS}:
        return False
    if _known_organization_names(value):
        return False
    words = normalized.split()
    if not 1 <= len(words) <= 5 or any(word in _NAME_NOISE for word in words):
        return False
    return True


def _is_title_line(line: str) -> bool:
    return bool(
        re.search(r"\bbuilding\b.+\busing\b.+", line, re.IGNORECASE)
        or re.search(r"\bcertificate\s+(?:in|of)\s+\S", line, re.IGNORECASE)
        or re.search(r"\bcertificate\s+of\s+completion\s*[-:–—]\s*\S", line, re.IGNORECASE)
    )


def _strip_issuer_suffix(value: str) -> str:
    match = re.match(r"^(.+?)\s+by\s+(.+)$", value, re.IGNORECASE)
    if (
        match
        and not re.search(
            r"\b(?:completed|earned|awarded|presented)\s*$",
            match.group(1),
            re.IGNORECASE,
        )
        and _looks_like_organization(match.group(2))
    ):
        return match.group(1).strip(" \t.,:;-")
    return value.strip(" \t.,:;-")


def _extract_title_from_line(line: str) -> Optional[str]:
    completion = re.match(
        r"^\s*certificate\s+of\s+completion\s*[-:–—]\s*(.+)$",
        line,
        re.IGNORECASE,
    )
    if completion:
        return _strip_issuer_suffix(completion.group(1))

    title = _strip_issuer_suffix(line)
    if title != line.strip(" \t.,:;-"):
        return title

    certificate = re.match(r"^\s*certificate\s+(?:in|of)\s+(.+)$", line, re.IGNORECASE)
    if certificate:
        value = certificate.group(1).strip(" \t.,:;-")
        if _normalized_text(value) != "completion":
            return _strip_issuer_suffix(value)
    return None


def _looks_like_prominent_title(line: str) -> bool:
    words = line.strip(" \t.,:;-").split()
    if not 3 <= len(words) <= 10:
        return False
    if _normalized_text(line) == "certificate of completion":
        return False
    title_connectors = {"and", "by", "for", "in", "of", "on", "the", "to", "with"}
    content_words = [word for word in words if word.casefold() not in title_connectors]
    return bool(content_words) and all(word[:1].isupper() for word in content_words)


def _following_name(lines: List[str], start: int) -> Optional[str]:
    parts: List[str] = []
    for line in lines[start : start + 3]:
        if _is_label_only(line) or any(
            _extract_labeled_value(line, (label,)) is not None for label in _DOCUMENT_LABELS
        ):
            break
        candidate = _clean_name_candidate(line)
        if not _is_valid_name(candidate) or _is_title_line(line):
            break
        parts.append(candidate)
        if len(candidate.split()) > 1:
            break
    combined = " ".join(parts)
    return combined if len(combined.split()) >= 2 and _is_valid_name(combined) else None


def get_ocr_reader():
    """Lazily initialize and cache the EasyOCR English reader."""
    global _reader
    if _reader is not None:
        return _reader

    try:
        import easyocr

        logger.info("Initializing EasyOCR reader (CPU mode)...")
        _reader = easyocr.Reader(["en"], gpu=False)
        logger.info("EasyOCR reader initialized successfully.")
        return _reader
    except ImportError:
        logger.warning("easyocr package is not installed; OCR fallback mode active.")
        return None
    except Exception as e:
        logger.error(f"Failed to initialize EasyOCR: {e}")
        return None


def _pdf_bytes_to_images(pdf_bytes: bytes, max_pages: int = 3) -> List[np.ndarray]:
    """Render PDF pages to RGB numpy arrays for EasyOCR using pypdfium2."""
    import pypdfium2 as pdfium

    images: List[np.ndarray] = []
    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        page_count = min(len(pdf), max_pages)
        for idx in range(page_count):
            page = pdf[idx]
            bitmap = page.render(scale=2.0)
            pil_image = bitmap.to_pil().convert("RGB")
            images.append(np.array(pil_image))
            page.close()
    finally:
        pdf.close()
    return images


def _image_bytes_to_array(image_bytes: bytes) -> np.ndarray:
    """Decode raster image bytes into an RGB numpy array."""
    pil_image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    return np.array(pil_image)


class OCRService:
    """EasyOCR extraction and structured field parsing for certificates and IDs."""

    @staticmethod
    def extract_text_lines(
        file_bytes: bytes, filename: str
    ) -> Tuple[List[Dict[str, Any]], str]:
        """Run EasyOCR on image or PDF bytes and return line dicts with confidence."""
        reader = get_ocr_reader()
        if reader is None:
            mock_lines = OCRService._mock_ocr_lines(filename)
            return [{"text": line, "confidence": 0.92} for line in mock_lines], "mock_fallback"

        ext = os.path.splitext(filename or "")[1].lower()
        try:
            if ext == ".pdf":
                pages = _pdf_bytes_to_images(file_bytes)
            else:
                pages = [_image_bytes_to_array(file_bytes)]
        except Exception as e:
            logger.error(f"Failed to decode uploaded document '{filename}' for OCR: {e}")
            return [], "easyocr"

        extracted_lines: List[Dict[str, Any]] = []
        for page_arr in pages:
            try:
                results = reader.readtext(page_arr, width_ths=1.2)
                for _, text, conf in results:
                    cleaned = (text or "").strip()
                    if cleaned:
                        extracted_lines.append(
                            {"text": cleaned, "confidence": round(float(conf), 4)}
                        )
            except Exception as e:
                logger.error(f"EasyOCR readtext failed on page of '{filename}': {e}")

        logger.info(f"EasyOCR extracted {len(extracted_lines)} lines from '{filename}'.")
        return extracted_lines, "easyocr"

    @staticmethod
    def _mock_ocr_lines(filename: str) -> List[str]:
        """Fallback mock text only used when EasyOCR library is unavailable."""
        name_hint = "JOHN DOE"
        doc_id = "1234 5678 9012"
        dob = "15/08/1995"
        issue_date = "10/05/2025"
        cert_no = "STAN-A1B2C3D4"
        lower_fn = (filename or "").lower()

        pan_match = re.search(r"([A-Za-z]{5}\d{4}[A-Za-z])", filename or "")
        cert_match = re.search(r"([A-Za-z]{4}-[A-Fa-f0-9]{8})", filename or "")

        if cert_match:
            cert_no = doc_id = cert_match.group(1).upper()
            name_hint = "Alex Chen"
            issue_date = "15/06/2025"
        elif pan_match:
            doc_id = pan_match.group(1).upper()
            dob = "24-11-1990"

        return [
            "Stanford Continuing Studies" if cert_match else "GOVERNMENT OF INDIA",
            f"Name: {name_hint}",
            f"DOB: {dob}",
            f"ID Number: {doc_id}",
            f"Certificate Number: {cert_no}",
            f"Date of Issue: {issue_date}",
        ]

    @classmethod
    def parse_document_fields(cls, file_bytes: bytes, filename: str) -> Dict[str, Any]:
        """Extract raw OCR lines, confidence stats, and structured document fields."""
        line_items, engine = cls.extract_text_lines(file_bytes, filename)
        lines = [item["text"] for item in line_items]
        confidences = [item["confidence"] for item in line_items]
        full_text = "\n".join(lines)

        avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
        min_conf = round(min(confidences), 4) if confidences else 0.0
        low_conf_count = sum(1 for c in confidences if c < 0.5)

        extracted: Dict[str, Any] = {
            "name": None,
            "issuer": None,
            "cert_type": None,
            "dob": None,
            "id_number": None,
            "issue_date": None,
            "doc_type": "other",
            "raw_text": full_text,
            "lines": line_items,
            "line_count": len(line_items),
            "average_confidence": avg_conf,
            "min_confidence": min_conf,
            "low_confidence_lines": low_conf_count,
            "engine": engine,
        }

        if not lines:
            return extracted

        # 1. Detect ID number and document type (certificate ID checked before Aadhaar)
        cert_match = re.search(r"\b([A-Z]{2,6})\s*-\s*([A-F0-9]{6,12})\b", full_text, re.IGNORECASE)
        if not cert_match:
            cert_match = re.search(
                r"(?:certificate\s*(?:number|no\.?|id)|cert\s*id)\s*[:\-]\s*([A-Z0-9]{2,6})\s*-\s*([A-Z0-9]{6,12})\b",
                full_text,
                re.IGNORECASE,
            )
        pan_match = re.search(r"\b([A-Z]{5}\d{4}[A-Z])\b", full_text, re.IGNORECASE)
        aadhaar_match = re.search(r"\b(\d{4}\s\d{4}\s\d{4})\b", full_text)
        if not aadhaar_match and ("aadhaar" in full_text.lower() or "uidai" in full_text.lower()):
            aadhaar_match = re.search(r"\b(\d{12})\b", full_text)

        if cert_match:
            extracted["id_number"] = f"{cert_match.group(1).upper()}-{cert_match.group(2).upper()}"
            extracted["doc_type"] = "certificate"
        elif pan_match:
            extracted["id_number"] = pan_match.group(1).upper()
            extracted["doc_type"] = "pan"
        elif aadhaar_match:
            raw_digits = re.sub(r"\s+", "", aadhaar_match.group(1))
            extracted["id_number"] = (
                f"{raw_digits[:4]} {raw_digits[4:8]} {raw_digits[8:]}"
                if len(raw_digits) == 12
                else aadhaar_match.group(1)
            )
            extracted["doc_type"] = "aadhaar"
        elif any(
            marker in full_text.lower()
            for marker in (
                "certificate",
                "certify",
                "credential",
                "diploma",
                "completed by",
                "earned by",
                "awarded to",
                "presented to",
                "learning path",
                "course completed",
            )
        ):
            extracted["doc_type"] = "certificate"

        # 2. Extract Dates (numeric + month-name formats)
        month_date_pat = (
            r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
            r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
            r"\s+\d{1,2},?\s+\d{4}\b"
            r"|\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
            r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
            r"\s+\d{4}\b"
        )
        numeric_date_pat = r"\b(?:\d{1,2}[/\-]\d{1,2}[/\-]\d{4}|\d{4}[/\-]\d{2}[/\-]\d{2})\b"

        dob_keywords = ("dob", "birth", "born", "birthdate")
        issue_keywords = ("issue", "issued", "date of issue", "date:", "awarded on", "created")

        for idx, line in enumerate(lines):
            lower_line = line.lower()
            found_dates = re.findall(numeric_date_pat, line) + re.findall(
                month_date_pat, line, re.IGNORECASE
            )
            if not found_dates and _is_label_only(line, _DATE_LABELS) and idx + 1 < len(lines):
                found_dates = re.findall(numeric_date_pat, lines[idx + 1]) + re.findall(
                    month_date_pat, lines[idx + 1], re.IGNORECASE
                )
                lower_line = "date:"
            for d_str in found_dates:
                if any(kw in lower_line for kw in dob_keywords) and not extracted["dob"]:
                    extracted["dob"] = d_str
                elif any(kw in lower_line for kw in issue_keywords) and not extracted["issue_date"]:
                    extracted["issue_date"] = d_str
                elif extracted["doc_type"] == "certificate" and not extracted["issue_date"]:
                    extracted["issue_date"] = d_str
                elif not extracted["dob"]:
                    extracted["dob"] = d_str
                elif not extracted["issue_date"]:
                    extracted["issue_date"] = d_str

        # 3. Extract Holder / Recipient Name
        for idx, line in enumerate(lines):
            labeled_value = _extract_labeled_value(line, _RECIPIENT_LABELS)
            if labeled_value:
                candidate = _clean_name_candidate(labeled_value)
                if _is_valid_name(candidate) and not _is_title_line(labeled_value):
                    extracted["name"] = candidate
                    break
            if _is_label_only(line, _RECIPIENT_LABELS):
                candidate = _following_name(lines, idx + 1)
                if candidate:
                    extracted["name"] = candidate
                    break
            for pattern in _INLINE_RECIPIENT_PATTERNS:
                match = re.search(pattern, line, re.IGNORECASE)
                if match:
                    candidate = _clean_name_candidate(match.group(1))
                    if _is_valid_name(candidate):
                        extracted["name"] = candidate
                        break
            if extracted["name"]:
                break

        # Fallback: accept a clean name-like line, but never a field label or title.
        if not extracted["name"]:
            for line in lines:
                candidate = _clean_name_candidate(line)
                words = candidate.split()
                if (
                    2 <= len(words) <= 4
                    and _is_valid_name(candidate)
                    and not _is_label_only(line)
                    and not _is_title_line(line)
                ):
                    extracted["name"] = candidate
                    break

        # 4. Extract Issuer / Institution
        issuer_values: List[str] = []
        for idx, line in enumerate(lines):
            labeled_value = _extract_labeled_value(line, _ISSUER_LABELS)
            if labeled_value:
                candidate = labeled_value.strip()
                if (
                    not _is_label_only(candidate)
                    and not _is_title_line(candidate)
                    and not re.search(r"\d|https?://", candidate, re.IGNORECASE)
                ):
                    issuer_values.append(candidate)
            if _is_label_only(line, _ISSUER_LABELS):
                for candidate_line in lines[idx + 1 : idx + 4]:
                    if _is_label_only(candidate_line) or any(
                        _extract_labeled_value(candidate_line, (label,)) is not None
                        for label in _DOCUMENT_LABELS
                    ):
                        break
                    candidate = candidate_line.strip(" \t.,:;-")
                    if (
                        candidate
                        and not _is_title_line(candidate)
                        and not re.search(r"\d|https?://", candidate, re.IGNORECASE)
                    ):
                        issuer_values.append(candidate)
                        break

            if (
                _is_known_organization(line.strip(" \t.,:;-"))
                and _normalized_text(line) != "credly"
            ):
                issuer_values.append(line.strip(" \t.,:;-"))

            by_match = re.search(r"\bby\s+(.+?)\s*$", line, re.IGNORECASE)
            if by_match:
                prefix = line[: by_match.start()].rstrip()
                if not re.search(r"\b(?:completed|earned)\s*$", prefix, re.IGNORECASE):
                    candidate = by_match.group(1).strip(" \t.,:;-")
                    if _looks_like_organization(candidate):
                        issuer_values.append(candidate)

        if not issuer_values:
            org_keywords = (
                "university", "academy", "institute", "studies", "college", "school",
                "government of india", "income tax department", "unique identification authority",
            )
            for line in lines:
                if any(kw in line.lower() for kw in org_keywords):
                    issuer_values.append(line.strip())
            if not issuer_values and any(kw in full_text.lower() for kw in org_keywords):
                # Multi-box organization line at top of document
                top_words = " ".join(lines[:3]).strip()
                if any(kw in top_words.lower() for kw in org_keywords):
                    issuer_values.append(top_words)
        extracted["issuer"] = _merge_issuer_values(issuer_values)

        # 5. Extract Certificate Type / Program
        cert_type_labels = (
            "certificate type",
            "program",
            "course",
            "credential",
            "discipline",
            "title",
        )
        for idx, line in enumerate(lines):
            labeled_value = _extract_labeled_value(line, cert_type_labels)
            if labeled_value:
                extracted["cert_type"] = _strip_issuer_suffix(labeled_value)
            elif _is_label_only(line, cert_type_labels) and idx + 1 < len(lines):
                extracted["cert_type"] = _strip_issuer_suffix(lines[idx + 1])
            else:
                extracted["cert_type"] = _extract_title_from_line(line)
            if extracted["cert_type"]:
                break

        if not extracted["cert_type"]:
            for line in lines:
                if _is_title_line(line):
                    extracted["cert_type"] = _strip_issuer_suffix(line)
                    break

        if not extracted["cert_type"]:
            for line in lines:
                candidate = line.strip(" \t.,:;-")
                if (
                    _looks_like_prominent_title(candidate)
                    and candidate != extracted["name"]
                    and candidate != extracted["issuer"]
                    and not _is_label_only(candidate)
                    and not _is_known_organization(candidate)
                    and not any(
                        _extract_labeled_value(line, (label,)) is not None
                        for label in _DOCUMENT_LABELS
                    )
                    and not re.search(r"\d|https?://", candidate, re.IGNORECASE)
                    and not any(
                        re.search(pattern, line, re.IGNORECASE)
                        for pattern in _INLINE_RECIPIENT_PATTERNS
                    )
                ):
                    extracted["cert_type"] = candidate
                    break

        return extracted
