from __future__ import annotations

import io
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

logger = logging.getLogger("certverify")

_reader = None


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
        elif any(k in full_text.lower() for k in ("certificate", "certify", "credential", "diploma")):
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
        numeric_date_pat = r"\b(?:\d{2}[/\-]\d{2}[/\-]\d{4}|\d{4}[/\-]\d{2}[/\-]\d{2})\b"

        dob_keywords = ("dob", "birth", "born", "birthdate")
        issue_keywords = ("issue", "issued", "date of issue", "date:", "awarded on", "created")

        for line in lines:
            lower_line = line.lower()
            found_dates = re.findall(numeric_date_pat, line) + re.findall(
                month_date_pat, line, re.IGNORECASE
            )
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
        name_patterns = [
            r"(?:holder\s*name|holder|student\s*name|candidate\s*name|recipient|name)\s*[:\-]\s*([A-Za-z][A-Za-z.\s']{1,50})",
            r"(?:this is to certify that|certify that|awarded to|presented to)\s+([A-Za-z][A-Za-z.\s']{1,50}?)(?:\s+(?:has|for|on|in)|$)",
        ]
        for line in lines:
            for pat in name_patterns:
                match = re.search(pat, line, re.IGNORECASE)
                if match:
                    candidate = re.sub(r"\s+", " ", match.group(1)).strip(" .,-:")
                    if len(candidate) >= 3:
                        extracted["name"] = candidate
                        break
            if extracted["name"]:
                break

        # Fallback: look for line directly following "Name:" / "awarded to" / "certify that"
        if not extracted["name"]:
            for idx, line in enumerate(lines[:-1]):
                if re.search(r"(?:name|holder|recipient|certify that|awarded to|presented to)\s*[:\-]?\s*$", line, re.IGNORECASE):
                    parts = []
                    for j in range(idx + 1, min(idx + 3, len(lines))):
                        token = re.sub(r"[^A-Za-z\s.']", "", lines[j]).strip()
                        if not token or ":" in lines[j]:
                            break
                        parts.append(token)
                    candidate = " ".join(parts).strip()
                    if 2 <= len(candidate.split()) <= 4:
                        extracted["name"] = candidate
                        break

        # Final name heuristic: 2-4 word clean alpha line excluding organizational noise
        if not extracted["name"]:
            noise = {
                "government", "india", "authority", "department", "unique", "identification",
                "signature", "valid", "verified", "certificate", "continuing", "studies",
                "academy", "university", "income", "tax", "date", "issue", "number",
                "achievement", "completion", "credential", "official", "record",
            }
            for line in lines:
                clean_line = re.sub(r"[^A-Za-z\s]", "", line).strip()
                words = clean_line.split()
                if 2 <= len(words) <= 4 and all(w.lower() not in noise for w in words):
                    extracted["name"] = clean_line
                    break

        # 4. Extract Issuer / Institution
        issuer_patterns = [
            r"(?:issued\s*by|issuer|institution|organization|university|academy|authority)\s*[:\-]\s*(.+)",
        ]
        for line in lines:
            for pat in issuer_patterns:
                match = re.search(pat, line, re.IGNORECASE)
                if match:
                    extracted["issuer"] = match.group(1).strip()
                    break
            if extracted["issuer"]:
                break

        if not extracted["issuer"]:
            org_keywords = (
                "university", "academy", "institute", "studies", "college", "school",
                "government of india", "income tax department", "unique identification authority",
            )
            for line in lines:
                if any(kw in line.lower() for kw in org_keywords):
                    extracted["issuer"] = line.strip()
                    break
            if not extracted["issuer"] and any(kw in full_text.lower() for kw in org_keywords):
                # Multi-box organization line at top of document
                top_words = " ".join(lines[:3]).strip()
                if any(kw in top_words.lower() for kw in org_keywords):
                    extracted["issuer"] = top_words

        # 5. Extract Certificate Type / Program
        cert_type_patterns = [
            r"(?:certificate\s*type|program|course|credential|discipline)\s*[:\-]\s*(.+)",
            r"(?:certificate\s+(?:of|in)\s+)(.+)",
        ]
        for idx, line in enumerate(lines):
            for pat in cert_type_patterns:
                match = re.search(pat, line, re.IGNORECASE)
                if match:
                    extracted["cert_type"] = match.group(1).strip()
                    break
            if not extracted["cert_type"] and re.search(
                r"(?:certificate\s*type|program|course|credential|discipline)\s*[:\-]\s*$",
                line,
                re.IGNORECASE,
            ):
                if idx + 1 < len(lines):
                    extracted["cert_type"] = lines[idx + 1].strip()
            if extracted["cert_type"]:
                break

        return extracted
