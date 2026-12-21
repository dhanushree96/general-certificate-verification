from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import io
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ml-service")

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = Path(os.getenv("ML_MODEL_PATH", str(BASE_DIR / "model.onnx")))
DEFAULT_METADATA_PATH = Path(os.getenv("ML_METADATA_PATH", str(BASE_DIR / "model_metadata.json")))
ALLOW_HEURISTIC_FALLBACK = os.getenv("ML_ALLOW_HEURISTIC_FALLBACK", "false").lower() in {"1", "true", "yes"}

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]

try:
    import numpy as np
    from PIL import Image, UnidentifiedImageError
    import onnxruntime as ort

    ONNX_AVAILABLE = True
except ImportError as import_exc:
    logger.warning(f"ONNX inference dependencies missing: {import_exc}")
    np = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    UnidentifiedImageError = Exception  # type: ignore[assignment,misc]
    ort = None  # type: ignore[assignment]
    ONNX_AVAILABLE = False

try:
    import pypdfium2 as pdfium
except ImportError:
    pdfium = None  # type: ignore[assignment]


class MLRuntimeState:
    session: Any = None
    model_path: Path = DEFAULT_MODEL_PATH
    model_version: str = os.getenv("ML_MODEL_VERSION", "resnet18-onnx-v1.0")
    active_mode: str = "initializing"
    providers: List[str] = []
    metadata: Optional[Dict[str, Any]] = None
    load_error: Optional[str] = None


state = MLRuntimeState()


class PredictResponse(BaseModel):
    risk_score: float
    label: str
    confidence: float
    probabilities: Dict[str, float]
    model_version: str
    mode: str
    latency_ms: float
    input_shape: List[int]


def _load_model() -> None:
    state.session = None
    state.providers = []
    state.load_error = None
    state.model_path = Path(os.getenv("ML_MODEL_PATH", str(DEFAULT_MODEL_PATH)))

    if DEFAULT_METADATA_PATH.is_file():
        try:
            state.metadata = json.loads(DEFAULT_METADATA_PATH.read_text())
            state.model_version = str(state.metadata.get("model_version", state.model_version))
        except Exception as exc:
            logger.warning(f"Failed to parse model metadata '{DEFAULT_METADATA_PATH}': {exc}")

    if not ONNX_AVAILABLE or ort is None:
        state.active_mode = "onnxruntime_unavailable"
        state.load_error = "onnxruntime / numpy / pillow not available in runtime environment."
        logger.error(state.load_error)
        return

    if not state.model_path.is_file():
        state.active_mode = "heuristic_fallback" if ALLOW_HEURISTIC_FALLBACK else "model_missing"
        state.load_error = f"ONNX model file not found at '{state.model_path}'. Run train_export_onnx.py to generate it."
        logger.warning(state.load_error)
        return

    try:
        available_providers = ort.get_available_providers()
        preferred = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in available_providers]
        if not preferred:
            preferred = available_providers or ["CPUExecutionProvider"]

        logger.info(f"Loading ONNX model from {state.model_path} using providers={preferred}...")
        session = ort.InferenceSession(str(state.model_path), providers=preferred)
        state.session = session
        state.providers = session.get_providers()
        state.active_mode = "onnxruntime"
        logger.info(f"ONNX model loaded successfully ({state.model_version}, providers={state.providers}).")
    except Exception as exc:
        state.session = None
        state.active_mode = "heuristic_fallback" if ALLOW_HEURISTIC_FALLBACK else "load_error"
        state.load_error = f"Failed to load ONNX model '{state.model_path}': {exc}"
        logger.error(state.load_error)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _load_model()
    yield


app = FastAPI(
    title="CertVerify ML Forgery Detection Service",
    description="Phase 3 ResNet18 ONNX Runtime microservice for visual document tampering risk scoring.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health() -> Dict[str, Any]:
    model_loaded = state.session is not None
    model_exists = state.model_path.is_file()
    status_str = "ok" if model_loaded else "degraded"
    return {
        "status": status_str,
        "service": "certverify-ml",
        "onnx_available": ONNX_AVAILABLE,
        "model_exists": model_exists,
        "model_loaded": model_loaded,
        "model_path": str(state.model_path),
        "active_mode": state.active_mode,
        "model_version": state.model_version,
        "providers": state.providers,
        "error": state.load_error,
        "metadata": state.metadata,
    }


def _decode_to_pil_image(content: bytes, filename: str, content_type: str) -> "Image.Image":
    is_pdf = (
        filename.lower().endswith(".pdf")
        or content_type == "application/pdf"
        or content[:4] == b"%PDF"
    )
    if is_pdf:
        if pdfium is None:
            raise ValueError("PDF input received, but pypdfium2 is not installed.")
        pdf = pdfium.PdfDocument(content)
        try:
            if len(pdf) == 0:
                raise ValueError("Uploaded PDF contains no pages.")
            page = pdf[0]
            try:
                bitmap = page.render(scale=150.0 / 72.0)
                pil_img = bitmap.to_pil()
                return pil_img.convert("RGB")
            finally:
                page.close()
        finally:
            pdf.close()

    return Image.open(io.BytesIO(content)).convert("RGB")


def _preprocess_image(pil_img: "Image.Image") -> "np.ndarray":
    resample = getattr(getattr(Image, "Resampling", Image), "BILINEAR")
    resized = pil_img.resize((224, 224), resample=resample)
    arr = np.asarray(resized, dtype=np.float32) / 255.0

    mean = np.array(IMAGENET_MEAN, dtype=np.float32)
    std = np.array(IMAGENET_STD, dtype=np.float32)
    arr = (arr - mean) / std

    # HWC -> NCHW
    arr = np.transpose(arr, (2, 0, 1))
    return np.expand_dims(arr, axis=0).astype(np.float32)


def _run_onnx_inference(content: bytes, filename: str, content_type: str) -> PredictResponse:
    t0 = time.perf_counter()
    pil_img = _decode_to_pil_image(content, filename, content_type)
    img_tensor = _preprocess_image(pil_img)

    input_name = state.session.get_inputs()[0].name
    outputs = state.session.run(None, {input_name: img_tensor})
    logits = np.asarray(outputs[0], dtype=np.float32)

    exp_logits = np.exp(logits - np.max(logits, axis=-1, keepdims=True))
    probs = exp_logits / np.sum(exp_logits, axis=-1, keepdims=True)
    p_genuine = float(np.clip(probs[0, 0], 0.0, 1.0))
    p_forged = float(np.clip(probs[0, 1], 0.0, 1.0))

    risk_score = round(p_forged, 4)
    if risk_score >= 0.70:
        label = "forged"
    elif risk_score >= 0.35:
        label = "suspicious"
    else:
        label = "genuine"

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return PredictResponse(
        risk_score=risk_score,
        label=label,
        confidence=round(max(p_genuine, p_forged), 4),
        probabilities={"genuine": round(p_genuine, 4), "forged": round(p_forged, 4)},
        model_version=state.model_version,
        mode="onnxruntime",
        latency_ms=latency_ms,
        input_shape=list(img_tensor.shape),
    )


@app.post("/predict", response_model=PredictResponse)
async def predict(
    request: Request,
    file: Optional[UploadFile] = File(default=None),
) -> PredictResponse:
    """
    Predict visual forgery/tampering risk score in [0.0, 1.0] for an uploaded image/PDF
    or raw image bytes body.
    """
    filename = ""
    content_type = request.headers.get("content-type", "")
    if file is not None:
        filename = file.filename or "upload"
        content_type = file.content_type or content_type
        content = await file.read()
    else:
        content = await request.body()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty image payload. Provide multipart 'file' or raw image bytes.",
        )

    if state.session is not None and ONNX_AVAILABLE:
        try:
            return await asyncio.to_thread(_run_onnx_inference, content, filename, content_type)
        except (UnidentifiedImageError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or unsupported image/document payload: {exc}",
            )
        except Exception as exc:
            logger.exception(f"ONNX inference error: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"ML inference failed: {exc}",
            )

    if ALLOW_HEURISTIC_FALLBACK:
        t0 = time.perf_counter()
        flagged = any(k in filename.lower() for k in ("forged", "tampered", "fake", "suspicious"))
        risk = 0.85 if flagged else 0.08
        return PredictResponse(
            risk_score=risk,
            label="forged" if flagged else "genuine",
            confidence=risk if flagged else 1.0 - risk,
            probabilities={"genuine": round(1.0 - risk, 4), "forged": round(risk, 4)},
            model_version="heuristic-fallback-v1.0",
            mode="heuristic_fallback",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            input_shape=[1, 3, 224, 224],
        )

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "error": "ML forgery model is not loaded",
            "mode": state.active_mode,
            "reason": state.load_error,
        },
    )
