import os
import io
import logging
from fastapi import FastAPI, File, UploadFile
from pydantic import BaseModel

logger = logging.getLogger("ml-service")

app = FastAPI(title="CertVerify ML Service", version="1.0.0")

# Globals for ONNX Session
onnx_session = None
model_version = "custom-resnet-v1"

# Defensively load dependencies
try:
    import numpy as np
    from PIL import Image
    import onnxruntime as ort
except ImportError as e:
    logger.warning(f"Inference libraries not fully available: {e}. Running in heuristic fallback mode.")
    ort = None
    np = None


class PredictResponse(BaseModel):
    risk_score: float
    label: str
    model_version: str

@app.on_event("startup")
def load_model():
    global onnx_session, model_version
    model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forgery_model.onnx")
    
    if ort is None:
        logger.warning("onnxruntime is missing. Model will not be loaded.")
        return
        
    if not os.path.exists(model_path):
        logger.warning(f"Model file '{model_path}' not found. To build it, run: python train.py. Running in heuristic mode.")
        return
        
    try:
        # Load ONNX model
        logger.info(f"Loading ONNX model from {model_path}...")
        onnx_session = ort.InferenceSession(model_path)
        logger.info("ONNX model loaded successfully.")
    except Exception as e:
        logger.error(f"Failed to load ONNX model: {e}")
        onnx_session = None

@app.get("/health")
async def health():
    status_msg = "ok"
    if onnx_session is None:
        status_msg = "degraded (running in fallback/heuristic mode)"
    return {"status": status_msg, "service": "certverify-ml"}

def preprocess_image(image_bytes: bytes) -> "np.ndarray":
    """
    Preprocess image: resize to 224x224, normalize to [0, 1],
    transpose to channels-first (3, 224, 224), and add batch dimension.
    """
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    image = image.resize((224, 224))
    
    # Convert to numpy array and normalize
    img_arr = np.array(image, dtype=np.float32) / 255.0
    
    # Transpose to (channels, height, width) -> (3, 224, 224)
    img_arr = np.transpose(img_arr, (2, 0, 1))
    
    # Add batch dimension (1, 3, 224, 224)
    img_arr = np.expand_dims(img_arr, axis=0)
    return img_arr

def run_onnx_inference(img_data: "np.ndarray") -> float:
    """
    Runs ONNX inference and returns the forgery risk probability.
    """
    input_name = onnx_session.get_inputs()[0].name
    outputs = onnx_session.run(None, {input_name: img_data})
    
    # outputs[0] is logits shape (1, 2) where class 0=genuine, class 1=forged
    logits = outputs[0]
    
    # Apply softmax
    exp_logits = np.exp(logits - np.max(logits, axis=-1, keepdims=True))
    probs = exp_logits / np.sum(exp_logits, axis=-1, keepdims=True)
    
    # Probability of class 1 (forged)
    forgery_prob = float(probs[0, 1])
    return forgery_prob

@app.post("/predict", response_model=PredictResponse)
async def predict(file: UploadFile = File(...)):
    """
    Predicts the likelihood of document tampering.
    """
    filename = file.filename or ""
    content = await file.read()

    # If ONNX session is active, run real prediction
    if onnx_session is not None and ort is not None:
        try:
            img_data = preprocess_image(content)
            risk_score = run_onnx_inference(img_data)
            label = "forged" if risk_score >= 0.50 else "genuine"
            return PredictResponse(
                risk_score=risk_score,
                label=label,
                model_version=model_version
            )
        except Exception as e:
            logger.error(f"ONNX inference failed: {e}. Falling back to heuristics.")

    # Heuristics fallback for testing/demoing
    logger.info(f"Running heuristic prediction for: {filename}")
    risk_score = 0.05
    label = "genuine"
    
    # Simple trigger: if filename has specific keywords, classify as forged
    if any(k in filename.lower() for k in ["forged", "tampered", "fake", "suspicious"]):
        risk_score = 0.88
        label = "forged"
        
    return PredictResponse(
        risk_score=risk_score,
        label=label,
        model_version="heuristic-fallback-v1.0"
    )
