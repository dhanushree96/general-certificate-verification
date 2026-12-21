from __future__ import annotations

import difflib
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.models import Certificate, VerificationResult

ANOMALY_KEYWORDS = ("sample", "specimen", "void", "draft", "forged", "fake", "tampered", "not valid")

DATE_FORMATS = (
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%B %d, %Y",
    "%B %d %Y",
    "%b %d, %Y",
    "%b %d %Y",
    "%d %B %Y",
    "%d %b %Y",
)


def parse_flexible_date(date_str: Optional[str]) -> Optional[datetime]:
    """Parse common numeric or text date strings into a naive datetime."""
    if not date_str:
        return None
    cleaned = re.sub(r"\s+", " ", date_str.strip())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


def compare_names(ocr_name: Optional[str], db_name: Optional[str]) -> Tuple[str, float]:
    """
    Compare OCR-extracted name with the issued certificate holder name.
    Returns (match_level, similarity_ratio) where match_level is 'exact', 'fuzzy', or 'mismatch'.
    """
    if not ocr_name or not db_name:
        return "mismatch", 0.0

    o_clean = re.sub(r"\s+", " ", ocr_name.lower().strip())
    d_clean = re.sub(r"\s+", " ", db_name.lower().strip())

    if o_clean == d_clean:
        return "exact", 1.0

    o_words = set(re.findall(r"[a-z0-9]+", o_clean))
    d_words = set(re.findall(r"[a-z0-9]+", d_clean))
    if o_words and d_words:
        intersection = o_words.intersection(d_words)
        if len(intersection) >= min(len(o_words), len(d_words)) and (d_clean in o_clean or o_clean in d_clean):
            return "exact", 0.95

    ratio = difflib.SequenceMatcher(None, o_clean, d_clean).ratio()
    if ratio >= 0.80:
        return "fuzzy", round(ratio, 3)
    return "mismatch", round(ratio, 3)


def compare_issuer(ocr_issuer: Optional[str], raw_text: str, tenant_name: str, tenant_slug: str) -> str:
    """Check whether extracted issuer or document text aligns with the issuing tenant."""
    t_lower = tenant_name.lower()
    raw_lower = (raw_text or "").lower()

    if ocr_issuer:
        i_lower = ocr_issuer.lower()
        if t_lower in i_lower or i_lower in t_lower or tenant_slug.lower() in i_lower:
            return "match"
        ratio = difflib.SequenceMatcher(None, i_lower, t_lower).ratio()
        if ratio >= 0.72:
            return "match"
        # Check significant words
        t_words = {w for w in re.findall(r"[a-z0-9]+", t_lower) if len(w) > 3}
        i_words = {w for w in re.findall(r"[a-z0-9]+", i_lower) if len(w) > 3}
        if t_words and len(t_words.intersection(i_words)) >= 1:
            return "partial"
        return "mismatch"

    if t_lower in raw_lower or tenant_slug.lower() in raw_lower:
        return "match"
    return "missing"


def evaluate_document_rules(
    *,
    ocr_data: Dict[str, Any],
    filename: str,
    file_sha256: str,
    supplied_cert_number: Optional[str],
    matched_cert: Optional[Certificate],
    ml_risk_score: Optional[float] = None,
) -> Tuple[VerificationResult, List[Dict[str, str]], List[str]]:
    """
    Execute Phase 2 rule-based validation checks on OCR output and issued DB records.
    Returns (overall_result, rule_checks, anomaly_flags).
    """
    rule_checks: List[Dict[str, str]] = []
    anomaly_flags: List[str] = []

    doc_type = ocr_data.get("doc_type") or "other"
    raw_text = ocr_data.get("raw_text") or ""
    line_count = int(ocr_data.get("line_count") or 0)
    avg_conf = float(ocr_data.get("average_confidence") or 0.0)
    low_conf_lines = int(ocr_data.get("low_confidence_lines") or 0)
    id_number = ocr_data.get("id_number")
    ocr_name = ocr_data.get("name")
    ocr_issuer = ocr_data.get("issuer")
    ocr_cert_type = ocr_data.get("cert_type")
    ocr_issue_date = ocr_data.get("issue_date")
    ocr_dob = ocr_data.get("dob")

    hard_failure = False
    soft_warning = False

    def add_rule(rule: str, label: str, status: str, detail: str, flag_msg: Optional[str] = None):
        nonlocal hard_failure, soft_warning
        rule_checks.append({"rule": rule, "label": label, "status": status, "detail": detail})
        if status == "failed":
            hard_failure = True
            anomaly_flags.append(flag_msg or detail)
        elif status == "warning":
            soft_warning = True
            anomaly_flags.append(flag_msg or detail)

    # 1. OCR Text Presence
    if line_count == 0 or len(raw_text.strip()) < 5:
        add_rule(
            "ocr_text_presence",
            "OCR Text Readability",
            "failed",
            "No readable text extracted from uploaded document.",
            "Unreadable or blank document scan",
        )
    else:
        add_rule(
            "ocr_text_presence",
            "OCR Text Readability",
            "passed",
            f"Extracted {line_count} text lines via {ocr_data.get('engine', 'easyocr')}.",
        )

    # 2. OCR Confidence Check
    if line_count > 0:
        if avg_conf < 0.30:
            add_rule(
                "ocr_confidence",
                "OCR Confidence Threshold",
                "failed",
                f"Critically low OCR confidence ({avg_conf:.0%}); document text is unreliable.",
                f"Critically low OCR confidence ({avg_conf:.0%})",
            )
        elif avg_conf < 0.60 or (line_count >= 3 and low_conf_lines / line_count > 0.4):
            add_rule(
                "ocr_confidence",
                "OCR Confidence Threshold",
                "warning",
                f"Moderate/low OCR confidence ({avg_conf:.0%}, {low_conf_lines} low-confidence lines).",
                f"Low OCR confidence ({avg_conf:.0%})",
            )
        else:
            add_rule(
                "ocr_confidence",
                "OCR Confidence Threshold",
                "passed",
                f"Average OCR confidence {avg_conf:.0%} across {line_count} lines.",
            )

    # 3. Format Validation by Document Type
    if doc_type == "aadhaar":
        cleaned = re.sub(r"\s+", "", id_number or "")
        if len(cleaned) != 12 or not cleaned.isdigit() or len(set(cleaned)) == 1:
            add_rule(
                "id_format",
                "Aadhaar Number Format",
                "failed",
                "Invalid Aadhaar format (must be 12 non-identical digits).",
            )
        else:
            add_rule(
                "id_format",
                "Aadhaar Number Format",
                "passed",
                f"Valid 12-digit Aadhaar format ({id_number}).",
            )
    elif doc_type == "pan":
        if not id_number or not re.match(r"^[A-Z]{5}\d{4}[A-Z]$", id_number):
            add_rule(
                "id_format",
                "PAN Number Format",
                "failed",
                "Invalid PAN format (must match AAAAA9999A).",
            )
        else:
            add_rule(
                "id_format",
                "PAN Number Format",
                "passed",
                f"Valid PAN identifier format ({id_number}).",
            )
    elif doc_type == "certificate":
        candidate_id = id_number or supplied_cert_number
        if not candidate_id:
            add_rule(
                "id_format",
                "Certificate ID Presence",
                "failed",
                "No certificate number detected in scan or provided in lookup input.",
            )
        elif not re.match(r"^[A-Z]{2,6}-[A-F0-9]{6,12}$", candidate_id.upper()):
            add_rule(
                "id_format",
                "Certificate ID Format",
                "warning",
                f"Non-standard certificate ID pattern '{candidate_id}'.",
            )
        else:
            add_rule(
                "id_format",
                "Certificate ID Format",
                "passed",
                f"Valid certificate ID format ({candidate_id.upper()}).",
            )
    else:
        if id_number:
            add_rule("id_format", "Document ID Detection", "passed", f"Detected identifier: {id_number}.")
        else:
            add_rule(
                "id_format",
                "Document ID Detection",
                "warning",
                "Could not identify a structured certificate/ID number.",
            )

    # 4. Required Field Presence
    missing_critical: List[str] = []
    missing_secondary: List[str] = []
    if not ocr_name:
        missing_critical.append("holder name")
    if doc_type in ("aadhaar", "pan") and not ocr_dob:
        missing_secondary.append("date of birth")
    if doc_type == "certificate" and not ocr_issue_date:
        missing_secondary.append("issue date")

    if missing_critical:
        add_rule(
            "required_fields",
            "Required Fields Presence",
            "warning" if matched_cert else "failed",
            f"Missing critical OCR field(s): {', '.join(missing_critical)}.",
        )
    elif missing_secondary:
        add_rule(
            "required_fields",
            "Required Fields Presence",
            "warning",
            f"Optional/secondary field(s) not detected: {', '.join(missing_secondary)}.",
        )
    else:
        add_rule(
            "required_fields",
            "Required Fields Presence",
            "passed",
            "Expected document fields detected via OCR.",
        )

    # 5. Date Sanity Checks
    parsed_issue = parse_flexible_date(ocr_issue_date)
    parsed_dob = parse_flexible_date(ocr_dob)
    now = datetime.now()
    if parsed_issue and parsed_issue > now:
        add_rule(
            "date_validity",
            "Issue Date Validity",
            "failed",
            f"Extracted issue date ({ocr_issue_date}) is in the future.",
        )
    elif parsed_dob and (parsed_dob > now or parsed_dob.year < 1900):
        add_rule(
            "date_validity",
            "Birth Date Validity",
            "failed",
            f"Extracted DOB ({ocr_dob}) is out of valid range.",
        )
    elif parsed_issue or parsed_dob:
        add_rule(
            "date_validity",
            "Date Sanity Check",
            "passed",
            f"Extracted date(s) within valid chronological range.",
        )

    # 6. Explicit Cert Number vs OCR Cert Number Consistency
    if supplied_cert_number and id_number and doc_type == "certificate":
        if supplied_cert_number.strip().upper() != id_number.strip().upper():
            add_rule(
                "id_consistency",
                "ID Cross-Match",
                "failed",
                f"Submitted ID '{supplied_cert_number.upper()}' does not match OCR-extracted ID '{id_number.upper()}'.",
            )
        else:
            add_rule(
                "id_consistency",
                "ID Cross-Match",
                "passed",
                f"Submitted ID matches OCR-extracted certificate ID ({id_number.upper()}).",
            )

    # 7. Database Record Cross-Validation (Certificates)
    lookup_target = supplied_cert_number or (id_number if doc_type == "certificate" else None)
    if lookup_target:
        if not matched_cert:
            add_rule(
                "record_lookup",
                "Issued Registry Lookup",
                "failed",
                f"Certificate '{lookup_target.upper()}' not found in issued registry.",
            )
        else:
            add_rule(
                "record_lookup",
                "Issued Registry Lookup",
                "passed",
                f"Matched issued certificate {matched_cert.cert_number} ({matched_cert.tenant.name}).",
            )

            # Holder Name Match
            match_level, ratio = compare_names(ocr_name, matched_cert.holder_name)
            if match_level == "exact":
                add_rule(
                    "holder_match",
                    "Holder Name Match",
                    "passed",
                    f"OCR holder '{ocr_name}' matches issued record '{matched_cert.holder_name}'.",
                )
            elif match_level == "fuzzy":
                add_rule(
                    "holder_match",
                    "Holder Name Match",
                    "warning",
                    f"OCR holder '{ocr_name}' partially matches '{matched_cert.holder_name}' ({ratio:.0%} similarity).",
                )
            else:
                add_rule(
                    "holder_match",
                    "Holder Name Match",
                    "failed",
                    f"Holder name mismatch: OCR '{ocr_name or 'N/A'}' vs issued '{matched_cert.holder_name}'.",
                )

            # Issuer Match
            issuer_status = compare_issuer(
                ocr_issuer, raw_text, matched_cert.tenant.name, matched_cert.tenant.slug
            )
            if issuer_status == "match":
                add_rule(
                    "issuer_match",
                    "Issuer Alignment",
                    "passed",
                    f"Document references issuing institution '{matched_cert.tenant.name}'.",
                )
            elif issuer_status == "partial":
                add_rule(
                    "issuer_match",
                    "Issuer Alignment",
                    "warning",
                    f"Partial issuer match: OCR '{ocr_issuer}' vs '{matched_cert.tenant.name}'.",
                )
            elif issuer_status == "mismatch":
                add_rule(
                    "issuer_match",
                    "Issuer Alignment",
                    "failed",
                    f"Issuer mismatch: OCR '{ocr_issuer}' vs '{matched_cert.tenant.name}'.",
                )
            else:
                add_rule(
                    "issuer_match",
                    "Issuer Alignment",
                    "warning",
                    f"Issuing institution '{matched_cert.tenant.name}' not explicitly detected in OCR text.",
                )

            # Issue Date Match
            if parsed_issue:
                db_date = matched_cert.issue_date.date()
                if parsed_issue.date() == db_date:
                    add_rule(
                        "issue_date_match",
                        "Issue Date Match",
                        "passed",
                        f"OCR issue date ({parsed_issue.date().isoformat()}) matches issued record.",
                    )
                else:
                    add_rule(
                        "issue_date_match",
                        "Issue Date Match",
                        "warning",
                        f"Issue date discrepancy: OCR '{parsed_issue.date().isoformat()}' vs issued '{db_date.isoformat()}'.",
                    )

            # Cert Type Match
            if matched_cert.cert_type.lower() in raw_text.lower() or (
                ocr_cert_type and matched_cert.cert_type.lower() in ocr_cert_type.lower()
            ):
                add_rule(
                    "cert_type_match",
                    "Credential Type Match",
                    "passed",
                    f"Credential type '{matched_cert.cert_type}' confirmed in document text.",
                )

            # Exact Digital File Hash Match
            if file_sha256 == matched_cert.file_hash:
                rule_checks.append(
                    {
                        "rule": "file_hash_match",
                        "label": "Cryptographic File Hash",
                        "status": "passed",
                        "detail": "Uploaded file SHA-256 matches issued record hash exactly.",
                    }
                )
            else:
                rule_checks.append(
                    {
                        "rule": "file_hash_match",
                        "label": "Cryptographic File Hash",
                        "status": "info",
                        "detail": "Uploaded scan/render differs from canonical metadata hash (expected for image/PDF scans).",
                    }
                )

    # 8. Anomaly Keyword Scan (OCR text + filename)
    combined_lower = f"{raw_text} {filename}".lower()
    detected_anomalies = [kw for kw in ANOMALY_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", combined_lower)]
    if detected_anomalies:
        add_rule(
            "anomaly_keywords",
            "Anomaly Keyword Scan",
            "warning",
            f"Suspicious marker keyword(s) detected: {', '.join(detected_anomalies)}.",
        )
    else:
        add_rule(
            "anomaly_keywords",
            "Anomaly Keyword Scan",
            "passed",
            "No specimen/draft/tamper indicator keywords detected.",
        )

    # 9. Combine with Phase 3 ML risk score (when ML service provides one)
    if ml_risk_score is not None:
        if ml_risk_score >= 0.70:
            add_rule(
                "ml_forgery",
                "ML Forgery Detection",
                "failed",
                f"High ML forgery risk score ({ml_risk_score:.2f} >= 0.70).",
                f"High ML forgery risk score ({ml_risk_score:.2f})",
            )
        elif ml_risk_score >= 0.35:
            add_rule(
                "ml_forgery",
                "ML Forgery Detection",
                "warning",
                f"Elevated ML forgery risk score ({ml_risk_score:.2f} >= 0.35); escalated for review.",
                f"Elevated ML forgery risk score ({ml_risk_score:.2f})",
            )
        else:
            add_rule(
                "ml_forgery",
                "ML Forgery Detection",
                "passed",
                f"Low ML forgery risk score ({ml_risk_score:.2f} < 0.35).",
            )
    else:
        rule_checks.append(
            {
                "rule": "ml_forgery",
                "label": "ML Forgery Detection",
                "status": "info",
                "detail": "ML forgery detection service unavailable; evaluated via OCR and rule checks.",
            }
        )

    if hard_failure:
        overall = VerificationResult.invalid
    elif soft_warning:
        overall = VerificationResult.suspicious
    else:
        overall = VerificationResult.valid

    return overall, rule_checks, anomaly_flags
