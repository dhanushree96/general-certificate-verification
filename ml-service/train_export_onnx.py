"""
Train and export a ResNet18 document forgery detection model to ONNX format.

Supports:
1. Real labeled image folders (`--data-dir` with `genuine/` and `forged/` or
   `train/{genuine,forged}` + `val/{genuine,forged}` subdirectories).
2. Reproducible synthetic + augmentation fallback dataset when no real labeled
   dataset directory is provided (tampered crops, copy-move/splice artifacts,
   localized blur + JPEG double-recompression, and font/border shifts).

Outputs:
- `model.onnx` (ONNX graph taking `[batch, 3, 224, 224]` ImageNet-normalized RGB)
- `model_metadata.json` (preprocessing config, class mapping, metrics, parity report)
"""

from __future__ import annotations

import argparse
import inspect
import io
import json
import os
import random
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset, Subset
from torchvision import datasets, models, transforms

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
CLASS_NAMES = ["genuine", "forged"]  # 0 = genuine, 1 = forged


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _load_font(size: int) -> ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_base_document(rng: random.Random, np_rng: np.random.Generator) -> Image.Image:
    """Render a clean synthetic certificate/ID image across varied sizes and layouts."""
    width, height = rng.choice([(320, 240), (480, 340), (640, 440), (800, 560)])
    sx = width / 320.0
    sy = height / 240.0
    bg_choices = [
        (252, 250, 242),
        (246, 249, 255),
        (255, 255, 255),
        (248, 245, 238),
        (244, 247, 250),
    ]
    bg = rng.choice(bg_choices)
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    border_palette = [
        (30, 58, 138),
        (146, 112, 24),
        (24, 78, 68),
        (55, 65, 81),
        (109, 40, 217),
    ]
    accent = rng.choice(border_palette)

    # Outer and inner borders
    bw = max(2, int(3 * sx))
    draw.rectangle([int(8 * sx), int(8 * sy), width - int(9 * sx), height - int(9 * sy)], outline=accent, width=bw)
    if rng.random() < 0.8:
        draw.rectangle([int(14 * sx), int(14 * sy), width - int(15 * sx), height - int(15 * sy)], outline=accent, width=1)

    font_title = _load_font(max(11, int(13 * sy)))
    font_body = _load_font(max(10, int(11 * sy)))
    font_small = _load_font(max(9, int(9 * sy)))

    # Header block & title lines (varied styles)
    if rng.random() < 0.7:
        draw.rectangle([int(24 * sx), int(22 * sy), width - int(25 * sx), int(48 * sy)], fill=accent)
        header_fg = (255, 255, 255)
    else:
        draw.line([int(24 * sx), int(50 * sy), width - int(25 * sx), int(50 * sy)], fill=accent, width=bw)
        header_fg = accent

    headers = [
        "CERTVERIFY OFFICIAL CREDENTIAL",
        "STANFORD UNIVERSITY",
        "TECHSKILLS ACADEMY",
        "CERTIFICATE OF ACHIEVEMENT",
    ]
    draw.text((int(34 * sx), int(28 * sy)), rng.choice(headers), fill=header_fg, font=font_title)

    holder_names = ["Alex Chen", "Maria Santos", "James Wilson", "Priya Sharma", "Elena Rostova"]
    cert_ids = ["STAN-BF9F786B", "STAN-887A9C0D", "TECH-C401BBD5", "TECH-48DD03B1"]
    name = rng.choice(holder_names)
    cert_id = rng.choice(cert_ids)

    draw.text((int(34 * sx), int(66 * sy)), "THIS CERTIFIES THAT", fill=(85, 85, 95), font=font_small)
    draw.text((int(34 * sx), int(84 * sy)), f"Holder Name: {name}", fill=(20, 20, 28), font=font_title)
    if rng.random() < 0.6:
        draw.line([int(34 * sx), int(104 * sy), int(220 * sx), int(104 * sy)], fill=(160, 160, 170), width=1)

    draw.text((int(34 * sx), int(116 * sy)), f"Certificate ID: {cert_id}", fill=(40, 40, 50), font=font_body)
    draw.text((int(34 * sx), int(138 * sy)), "Issue Date: 2025-03-15", fill=(60, 60, 70), font=font_body)

    if rng.random() < 0.5:
        for y_pos in (160, 172, 184):
            line_len = rng.randint(120, 180)
            draw.line([int(34 * sx), int(y_pos * sy), int((34 + line_len) * sx), int(y_pos * sy)], fill=(180, 180, 190), width=max(1, int(sy)))
    else:
        draw.text((int(34 * sx), int(162 * sy)), "Credential: B.S. Computer Science", fill=(60, 60, 70), font=font_body)

    # Official circular seal (varied left/right placement)
    cx = int((258 if rng.random() < 0.8 else 245) * sx)
    cy = int((164 if rng.random() < 0.8 else 150) * sy)
    r = int(26 * min(sx, sy))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=accent, width=max(2, int(2 * sx)))
    draw.ellipse([cx - r + 5, cy - r + 5, cx + r - 5, cy + r - 5], outline=accent, width=1)
    draw.text((cx - int(15 * sx), cy - int(6 * sy)), "VALID", fill=accent, font=font_small)

    # Signature line
    draw.line([int(34 * sx), int(206 * sy), int(140 * sx), int(206 * sy)], fill=(90, 90, 100), width=1)
    draw.text((int(34 * sx), int(210 * sy)), "REGISTRAR", fill=(100, 100, 110), font=font_small)

    # Mild natural paper grain + subtle camera/scan variation
    arr = np.asarray(img, dtype=np.int16)
    grain = np_rng.integers(-3, 4, size=arr.shape, dtype=np.int16)
    arr = np.clip(arr + grain, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)

    if rng.random() < 0.5:
        angle = rng.uniform(-1.5, 1.5)
        img = img.rotate(angle, resample=Image.BILINEAR, fillcolor=bg)

    # Mild uniform JPEG compression simulating legitimate scan
    if rng.random() < 0.5:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=rng.randint(82, 95))
        buf.seek(0)
        img = Image.open(buf).convert("RGB")

    return img


def _apply_tampered_crop(img: Image.Image, rng: random.Random, np_rng: np.random.Generator) -> Image.Image:
    """Paste an altered/discolored rectangular patch over text or ID fields."""
    out = img.copy()
    draw = ImageDraw.Draw(out)
    sx = out.width / 320.0
    sy = out.height / 240.0
    x1 = int(rng.randint(28, 140) * sx)
    y1 = int(rng.randint(75, 145) * sy)
    w = int(rng.randint(75, 125) * sx)
    h = int(rng.randint(20, 36) * sy)
    patch_color = (rng.randint(215, 240), rng.randint(215, 240), rng.randint(215, 240))
    draw.rectangle([x1, y1, x1 + w, y1 + h], fill=patch_color, outline=(110, 110, 110), width=max(1, int(sx)))
    draw.text((x1 + 4, y1 + 4), "EDITED-9999", fill=(10, 10, 10), font=_load_font(max(10, int(11 * sy))))
    arr = np.asarray(out, dtype=np.int16)
    noise = np_rng.integers(-12, 13, size=(h, w, 3), dtype=np.int16)
    arr[y1 : y1 + h, x1 : x1 + w] = np.clip(arr[y1 : y1 + h, x1 : x1 + w] + noise, 0, 255)
    return Image.fromarray(arr.astype(np.uint8))


def _apply_copy_move_splice(img: Image.Image, rng: random.Random) -> Image.Image:
    """Copy a seal/text region and splice it onto another location with contrast shift."""
    out = img.copy()
    sx_scale = out.width / 320.0
    sy_scale = out.height / 240.0
    sx = int(rng.randint(210, 245) * sx_scale)
    sy = int(rng.randint(130, 160) * sy_scale)
    sw, sh = int(rng.randint(42, 62) * sx_scale), int(rng.randint(38, 58) * sy_scale)
    patch = out.crop((sx, sy, min(out.width, sx + sw), min(out.height, sy + sh)))

    patch_arr = np.asarray(patch, dtype=np.float32)
    patch_arr = np.clip(patch_arr * rng.uniform(0.82, 0.92), 0, 255).astype(np.uint8)
    patch = Image.fromarray(patch_arr)

    dx = int(rng.randint(30, 150) * sx_scale)
    dy = int(rng.randint(55, 165) * sy_scale)
    out.paste(patch, (dx, dy))
    draw = ImageDraw.Draw(out)
    draw.rectangle([dx, dy, dx + patch.width, dy + patch.height], outline=(140, 140, 140), width=max(1, int(sx_scale)))
    return out


def _apply_blur_jpeg_recompression(img: Image.Image, rng: random.Random) -> Image.Image:
    """Apply heavy JPEG recompression + localized blur tamper mask."""
    out = img.copy()
    sx_scale = out.width / 320.0
    sy_scale = out.height / 240.0
    x1 = int(rng.randint(30, 140) * sx_scale)
    y1 = int(rng.randint(70, 150) * sy_scale)
    x2 = min(out.width - 10, x1 + int(rng.randint(80, 130) * sx_scale))
    y2 = min(out.height - 10, y1 + int(rng.randint(35, 65) * sy_scale))
    region = out.crop((x1, y1, x2, y2)).filter(ImageFilter.GaussianBlur(radius=rng.uniform(1.4, 2.5)))

    buf = io.BytesIO()
    region.save(buf, format="JPEG", quality=rng.randint(10, 24))
    buf.seek(0)
    compressed_region = Image.open(buf).convert("RGB")
    out.paste(compressed_region, (x1, y1))

    buf2 = io.BytesIO()
    out.save(buf2, format="JPEG", quality=rng.randint(25, 42))
    buf2.seek(0)
    return Image.open(buf2).convert("RGB")


def _apply_font_border_shift(img: Image.Image, rng: random.Random) -> Image.Image:
    """Shift a horizontal/vertical strip of border or text to simulate clumsy editing."""
    out = img.copy()
    sx_scale = out.width / 320.0
    sy_scale = out.height / 240.0
    y1 = int(rng.randint(58, 165) * sy_scale)
    band_h = int(rng.randint(20, 32) * sy_scale)
    strip = out.crop((int(10 * sx_scale), y1, out.width - int(10 * sx_scale), min(out.height - 10, y1 + band_h)))
    shift_x = int(rng.choice([-10, -7, 7, 10]) * sx_scale)
    out.paste(strip, (max(0, int(10 * sx_scale) + shift_x), y1 + int(rng.choice([-3, 3]) * sy_scale)))

    draw = ImageDraw.Draw(out)
    draw.rectangle(
        [int(20 * sx_scale), y1, int(28 * sx_scale), y1 + band_h],
        fill=(220, 45, 45) if rng.random() < 0.3 else (60, 60, 70),
    )
    return out


class SyntheticForgeryDataset(Dataset):
    """Reproducible synthetic certificate dataset with realistic tampering artifacts."""

    def __init__(self, num_samples: int, seed: int, transform=None):
        self.num_samples = num_samples
        self.seed = seed
        self.transform = transform
        self.labels = [i % 2 for i in range(num_samples)]

    def __len__(self) -> int:
        return self.num_samples

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, int]:
        rng = random.Random(self.seed + idx * 7919)
        np_rng = np.random.default_rng(self.seed + idx * 104729)
        label = self.labels[idx]
        img = _render_base_document(rng, np_rng)

        if label == 1:
            ops = [
                lambda im: _apply_tampered_crop(im, rng, np_rng),
                lambda im: _apply_copy_move_splice(im, rng),
                lambda im: _apply_blur_jpeg_recompression(im, rng),
                lambda im: _apply_font_border_shift(im, rng),
            ]
            # Apply 1 or 2 tampering operations
            chosen = rng.sample(ops, k=rng.choice([1, 2]))
            for op in chosen:
                img = op(img)

        tensor = self.transform(img) if self.transform else transforms.ToTensor()(img)
        return tensor, label


def _build_real_datasets(
    data_dir: Path,
    train_transform,
    val_transform,
    val_split: float,
    seed: int,
) -> Tuple[Dataset, Dataset]:
    """Load real labeled images while enforcing genuine=0 and forged=1 class indices."""

    def remap_dataset(folder: Path, transform) -> Dataset:
        ds = datasets.ImageFolder(str(folder), transform=transform)
        missing = [c for c in CLASS_NAMES if c not in ds.class_to_idx]
        if missing:
            raise ValueError(
                f"Dataset directory '{folder}' must contain 'genuine' and 'forged' folders; missing: {missing}"
            )
        orig_to_target = {ds.class_to_idx["genuine"]: 0, ds.class_to_idx["forged"]: 1}
        ds.samples = [(p, orig_to_target[lbl]) for p, lbl in ds.samples]
        ds.targets = [s[1] for s in ds.samples]
        ds.class_to_idx = {"genuine": 0, "forged": 1}
        return ds

    if (data_dir / "train").is_dir() and (data_dir / "val").is_dir():
        return remap_dataset(data_dir / "train", train_transform), remap_dataset(
            data_dir / "val", val_transform
        )

    full_train = remap_dataset(data_dir, train_transform)
    full_val = remap_dataset(data_dir, val_transform)
    total = len(full_train)
    indices = list(range(total))
    random.Random(seed).shuffle(indices)
    val_count = max(1, int(total * val_split))
    val_idx = indices[:val_count]
    train_idx = indices[val_count:]
    return Subset(full_train, train_idx), Subset(full_val, val_idx)


def compute_roc_auc(y_true: List[int], y_scores: List[float]) -> Optional[float]:
    """Compute ROC-AUC cleanly using rank statistics without requiring scikit-learn."""
    positives = sum(1 for y in y_true if y == 1)
    negatives = len(y_true) - positives
    if positives == 0 or negatives == 0:
        return None
    paired = sorted(zip(y_scores, y_true), key=lambda pair: pair[0])
    rank_sum = 0.0
    i = 0
    while i < len(paired):
        j = i
        while j < len(paired) and paired[j][0] == paired[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            if paired[k][1] == 1:
                rank_sum += avg_rank
        i = j
    auc = (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)
    return round(float(auc), 4)


def build_resnet18(pretrained: bool) -> Tuple[nn.Module, bool]:
    """Build ResNet18 binary classifier (genuine=0, forged=1)."""
    used_pretrained = False
    weights = None
    if pretrained:
        try:
            weights = models.ResNet18_Weights.DEFAULT
            model = models.resnet18(weights=weights)
            used_pretrained = True
        except Exception as exc:
            print(f"[warn] Could not load pretrained ResNet18 weights ({exc}); using random initialization.")
            model = models.resnet18(weights=None)
    else:
        model = models.resnet18(weights=None)

    in_features = model.fc.in_features
    model.fc = nn.Linear(in_features, 2)
    return model, used_pretrained


def verify_onnx_parity(
    pt_model: nn.Module,
    onnx_path: Path,
    sample_batch: torch.Tensor,
) -> Dict[str, float]:
    """Verify numerical parity between PyTorch and ONNX Runtime."""
    import onnxruntime as ort

    pt_model.eval()
    test_batches = [
        torch.randn(1, 3, 224, 224, dtype=torch.float32),
        sample_batch[: min(4, sample_batch.shape[0])].cpu().float(),
    ]

    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name

    max_logit_diff = 0.0
    max_prob_diff = 0.0
    total_preds = 0
    matching_labels = 0

    with torch.no_grad():
        for batch in test_batches:
            pt_logits = pt_model(batch).numpy()
            pt_probs = torch.softmax(torch.from_numpy(pt_logits), dim=-1).numpy()

            ort_logits = session.run(None, {input_name: batch.numpy()})[0]
            exp_l = np.exp(ort_logits - np.max(ort_logits, axis=-1, keepdims=True))
            ort_probs = exp_l / np.sum(exp_l, axis=-1, keepdims=True)

            max_logit_diff = max(max_logit_diff, float(np.max(np.abs(pt_logits - ort_logits))))
            max_prob_diff = max(max_prob_diff, float(np.max(np.abs(pt_probs - ort_probs))))

            pt_labels = np.argmax(pt_probs, axis=-1)
            ort_labels = np.argmax(ort_probs, axis=-1)
            total_preds += len(pt_labels)
            matching_labels += int(np.sum(pt_labels == ort_labels))

    agreement = matching_labels / max(1, total_preds)
    if max_logit_diff > 1e-3 or max_prob_diff > 1e-4 or agreement < 1.0:
        raise RuntimeError(
            f"ONNX parity check failed: max_logit_diff={max_logit_diff:.6e}, "
            f"max_prob_diff={max_prob_diff:.6e}, agreement={agreement:.2%}"
        )

    return {
        "max_abs_logit_diff": round(max_logit_diff, 8),
        "max_abs_prob_diff": round(max_prob_diff, 8),
        "label_agreement": agreement,
    }


def parse_args() -> argparse.Namespace:
    base_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Train ResNet18 forgery detector and export to ONNX.")
    parser.add_argument("--data-dir", type=str, default=None, help="Optional directory with genuine/ and forged/ images")
    parser.add_argument("--output", type=str, default=str(base_dir / "model.onnx"), help="Output ONNX file path")
    parser.add_argument(
        "--metadata-output",
        type=str,
        default=str(base_dir / "model_metadata.json"),
        help="Output metadata JSON path",
    )
    parser.add_argument("--samples", type=int, default=240, help="Synthetic samples when --data-dir is omitted")
    parser.add_argument("--epochs", type=int, default=6, help="Training epochs")
    parser.add_argument("--batch-size", type=int, default=16, help="Batch size")
    parser.add_argument("--lr", type=float, default=3e-4, help="Learning rate")
    parser.add_argument("--val-split", type=float, default=0.2, help="Validation split ratio")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--no-pretrained", action="store_true", help="Do not load pretrained ImageNet weights")
    parser.add_argument("--model-version", type=str, default="resnet18-onnx-v1.0", help="Model version identifier")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    set_seed(args.seed)
    start_ts = time.perf_counter()

    eval_transform = transforms.Compose(
        [
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ]
    )
    train_transform = transforms.Compose(
        [
            transforms.Resize((224, 224)),
            transforms.ColorJitter(brightness=0.05, contrast=0.05),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ]
    )

    data_source = "synthetic"
    if args.data_dir and Path(args.data_dir).is_dir():
        data_source = f"folder:{Path(args.data_dir).resolve()}"
        train_ds, val_ds = _build_real_datasets(
            Path(args.data_dir), train_transform, eval_transform, args.val_split, args.seed
        )
    else:
        val_count = max(16, int(args.samples * args.val_split))
        train_count = max(32, args.samples - val_count)
        train_ds = SyntheticForgeryDataset(train_count, seed=args.seed, transform=train_transform)
        val_ds = SyntheticForgeryDataset(val_count, seed=args.seed + 99999, transform=eval_transform)

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False, num_workers=0)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, used_pretrained = build_resnet18(pretrained=not args.no_pretrained)
    model = model.to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)

    print(
        f"Training ResNet18 ({'pretrained' if used_pretrained else 'scratch'}) | "
        f"source={data_source} | train={len(train_ds)} val={len(val_ds)} epochs={args.epochs} device={device}"
    )

    best_val_acc = -1.0
    best_state = None
    last_val_auc = None
    sample_val_batch = None

    for epoch in range(1, args.epochs + 1):
        model.train()
        running_loss = 0.0
        train_correct = 0
        train_total = 0

        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            logits = model(x)
            loss = criterion(logits, y)
            loss.backward()
            optimizer.step()

            running_loss += loss.item() * x.size(0)
            preds = torch.argmax(logits, dim=1)
            train_correct += int((preds == y).sum().item())
            train_total += x.size(0)

        model.eval()
        val_loss = 0.0
        val_correct = 0
        val_total = 0
        y_true: List[int] = []
        y_scores: List[float] = []

        with torch.no_grad():
            for x, y in val_loader:
                if sample_val_batch is None:
                    sample_val_batch = x.clone()
                x, y = x.to(device), y.to(device)
                logits = model(x)
                loss = criterion(logits, y)
                probs = torch.softmax(logits, dim=1)[:, 1]
                preds = torch.argmax(logits, dim=1)

                val_loss += loss.item() * x.size(0)
                val_correct += int((preds == y).sum().item())
                val_total += x.size(0)
                y_true.extend(y.cpu().tolist())
                y_scores.extend(probs.cpu().tolist())

        train_acc = train_correct / max(1, train_total)
        val_acc = val_correct / max(1, val_total)
        val_auc = compute_roc_auc(y_true, y_scores)
        last_val_auc = val_auc

        print(
            f"Epoch {epoch}/{args.epochs} | "
            f"train_loss={running_loss / max(1, train_total):.4f} train_acc={train_acc:.3f} | "
            f"val_loss={val_loss / max(1, val_total):.4f} val_acc={val_acc:.3f} val_auc={val_auc}"
        )

        if val_acc >= best_val_acc:
            best_val_acc = val_acc
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    model = model.cpu().eval()

    output_path = Path(args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    dummy_input = torch.randn(1, 3, 224, 224, dtype=torch.float32)

    export_kwargs = {
        "export_params": True,
        "opset_version": 17,
        "do_constant_folding": True,
        "input_names": ["input"],
        "output_names": ["logits"],
        "dynamic_axes": {"input": {0: "batch_size"}, "logits": {0: "batch_size"}},
    }
    if "dynamo" in inspect.signature(torch.onnx.export).parameters:
        export_kwargs["dynamo"] = False

    torch.onnx.export(model, dummy_input, str(output_path), **export_kwargs)
    print(f"Exported ONNX model to {output_path} ({output_path.stat().st_size / (1024 * 1024):.2f} MB)")

    try:
        import onnx

        onnx_model = onnx.load(str(output_path))
        onnx.checker.check_model(onnx_model)
        print("ONNX graph validation passed (onnx.checker.check_model).")
    except ImportError:
        print("[warn] 'onnx' package not installed; skipped onnx.checker.check_model.")

    if sample_val_batch is None:
        sample_val_batch = dummy_input
    parity = verify_onnx_parity(model, output_path, sample_val_batch)
    print(f"ONNX parity check PASSED: {parity}")

    metadata = {
        "model_version": args.model_version,
        "architecture": "resnet18",
        "pretrained_backbone": used_pretrained,
        "trained_on": data_source,
        "classes": {"0": "genuine", "1": "forged"},
        "input_size": [224, 224],
        "normalization": {"mean": IMAGENET_MEAN, "std": IMAGENET_STD},
        "train_samples": len(train_ds),
        "val_samples": len(val_ds),
        "best_val_accuracy": round(best_val_acc, 4),
        "last_val_roc_auc": last_val_auc,
        "parity": parity,
        "exported_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "training_seconds": round(time.perf_counter() - start_ts, 2),
        "notes": (
            "Synthetic augmentation baseline; fine-tune with --data-dir on real labeled genuine/forged certificates for production accuracy."
            if data_source == "synthetic"
            else "Trained on supplied labeled dataset."
        ),
    }
    metadata_path = Path(args.metadata_output).resolve()
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Wrote model metadata to {metadata_path}")


if __name__ == "__main__":
    main()
