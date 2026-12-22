"""
AI Microservice - XLM-Roberta Content Classification
Model đã fine-tuned với 2 labels:
  - LABEL_0 (L0): TOXIC  - phát hiện nội dung độc hại, thù hận
  - LABEL_1 (L1): SPAM   - phát hiện spam, quảng cáo rác
"""

import json
import os
import sys
import torch
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import uvicorn

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
MODEL_DIR = Path(__file__).parent.parent / "final_model"
PORT = int(os.environ.get("AI_PORT", 8000))

# BUG-016 (S7): API key tùy chọn — nếu set AI_API_KEY thì /analyze bắt buộc header X-API-Key.
# Đọc từ env; nếu chưa có, thử đọc project root .env (để local dev không cần export thủ công).
if not os.environ.get("AI_API_KEY"):
    root_env = Path(__file__).parent.parent / ".env"
    if root_env.exists():
        for line in root_env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                if k.strip() == "AI_API_KEY":
                    os.environ["AI_API_KEY"] = v.strip().strip('"').strip("'")
                    break

AI_API_KEY = os.environ.get("AI_API_KEY", "")

def require_api_key(x_api_key: str = Header(default="")) -> None:
    """Chặn request thiếu/sai key khi AI_API_KEY được cấu hình."""
    if AI_API_KEY and x_api_key != AI_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")

# Ngưỡng quyết định label: đọc từ tệp cấu hình đi kèm mô hình, KHÔNG ghi cứng.
# Ngưỡng tối ưu được chọn trên tập kiểm định (quét precision-recall, xem Bảng 4.6).
DEFAULT_THRESHOLDS = {"toxic": 0.5, "spam": 0.5}


def load_thresholds():
    """Nạp ngưỡng theo thứ tự: AI_THRESHOLDS_FILE -> final_model/thresholds.json
    -> ai_service/thresholds.json. Thiếu tệp thì dùng mặc định 0,5."""
    thresholds = dict(DEFAULT_THRESHOLDS)
    candidates = []
    env_path = os.environ.get("AI_THRESHOLDS_FILE")
    if env_path:
        candidates.append(Path(env_path))
    candidates.append(MODEL_DIR / "thresholds.json")
    candidates.append(Path(__file__).parent / "thresholds.json")

    for path in candidates:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # tệp hỏng: bỏ qua, thử đường dẫn tiếp theo
            logger.warning(f"Cannot read thresholds file {path}: {exc}")
            continue
        for key in ("toxic", "spam"):
            value = data.get(key)
            if isinstance(value, (int, float)) and 0 < float(value) < 1:
                thresholds[key] = float(value)
        logger.info(
            "Thresholds loaded from %s: toxic=%s, spam=%s",
            path, thresholds["toxic"], thresholds["spam"]
        )
        return thresholds

    logger.warning("No thresholds file found, falling back to 0.5 for both labels")
    return thresholds


thresholds = load_thresholds()
SPAM_THRESHOLD = thresholds["spam"]    # LABEL_1 (L1)
TOXIC_THRESHOLD = thresholds["toxic"]  # LABEL_0 (L0)

# BUG-016: giới hạn độ dài text tránh DoS (model chỉ nhận 512 tokens, phần dư vô ích)
MAX_TEXT_LENGTH = 10000

# ── Global model state ────────────────────────────────────────────────────────
tokenizer = None
model = None
device = None

# ── Schemas ───────────────────────────────────────────────────────────────────
class AnalyzeRequest(BaseModel):
    text: str

class AnalyzeResponse(BaseModel):
    spam_score: float
    toxicity_score: float
    label: str
    raw_scores: dict

# ── Startup (BUG-034: dùng lifespan thay vì @app.on_event deprecated) ─────────
async def load_model():
    global tokenizer, model, device

    logger.info(f"Loading model from: {MODEL_DIR}")

    if not MODEL_DIR.exists():
        logger.error(f"Model directory not found: {MODEL_DIR}")
        raise RuntimeError(f"Model directory not found: {MODEL_DIR}")

    # Chọn device
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info(f"Using device: {device}")

    # Load tokenizer & model
    tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR), local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        str(MODEL_DIR),
        local_files_only=True
    )
    model.to(device)
    model.eval()

    logger.info("Model loaded successfully!")
    logger.info(f"num_labels: {model.config.num_labels}")
    logger.info("Label mapping: LABEL_0=TOXIC, LABEL_1=SPAM")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """BUG-034: thay thế @app.on_event("startup") — cú pháp hiện đại của FastAPI."""
    await load_model()
    yield


# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Content Moderation AI Service",
    description="XLM-Roberta based spam & toxicity classifier. LABEL_0=TOXIC, LABEL_1=SPAM",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5000", "http://localhost:3000"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)

# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "model_loaded": model is not None,
        "device": str(device) if device else "unknown",
        "labels": {
            "LABEL_0": "TOXIC",
            "LABEL_1": "SPAM"
        },
        "thresholds": {
            "spam": SPAM_THRESHOLD,
            "toxic": TOXIC_THRESHOLD
        }
    }

@app.post("/analyze", response_model=AnalyzeResponse, dependencies=[Depends(require_api_key)])
async def analyze(req: AnalyzeRequest):
    if model is None or tokenizer is None:
        raise HTTPException(status_code=503, detail="Model not loaded yet")

    text = req.text.strip()
    if not text:
        return AnalyzeResponse(
            spam_score=0.0,
            toxicity_score=0.0,
            label="NORMAL",
            raw_scores={"TOXIC": 0.0, "SPAM": 0.0}
        )

    # BUG-016: cắt ngắn text quá dài trước khi tokenize
    if len(text) > MAX_TEXT_LENGTH:
        text = text[:MAX_TEXT_LENGTH]

    # Tokenize (tối đa 512 tokens)
    inputs = tokenizer(
        text,
        return_tensors="pt",
        truncation=True,
        max_length=512,
        padding=True
    )
    inputs = {k: v.to(device) for k, v in inputs.items()}

    with torch.no_grad():
        outputs = model(**inputs)
        logits = outputs.logits  # shape: [1, 2]

    # Multi-label: dùng sigmoid (không phải softmax)
    probs = torch.sigmoid(logits).squeeze().cpu().tolist()

    # Đảm bảo probs là list 2 phần tử
    if isinstance(probs, float):
        probs = [probs, 0.0]

    # LABEL_0 = TOXIC, LABEL_1 = SPAM (từ kết quả test)
    toxicity_score = float(probs[0])
    spam_score = float(probs[1])

    raw_scores = {
        "TOXIC": round(toxicity_score, 4),
        "SPAM": round(spam_score, 4)
    }

    # Quyết định label tổng (ưu tiên TOXIC > SPAM > NORMAL)
    if toxicity_score >= TOXIC_THRESHOLD and toxicity_score >= spam_score:
        final_label = "TOXIC"
    elif spam_score >= SPAM_THRESHOLD:
        final_label = "SPAM"
    else:
        final_label = "NORMAL"

    logger.info(
        f"Analyzed (len={len(text)}): label={final_label}, "
        f"toxic={toxicity_score:.4f}, spam={spam_score:.4f}"
    )

    return AnalyzeResponse(
        spam_score=round(spam_score, 4),
        toxicity_score=round(toxicity_score, 4),
        label=final_label,
        raw_scores=raw_scores
    )

# ── Main ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=PORT,
        log_level="info",
        reload=False
    )
