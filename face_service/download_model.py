"""Image build vaqtida: modelni yuklab oladi va ishlatilmaydigan .onnx fayllarni o'chiradi.

FaceAnalysis(allowed_modules=...) ruxsat etilmagan modellarni ham ishga tushganda o'qib, keyin tashlaydi —
fayllarni o'chirish image hajmini va ishga tushish vaqtini kamaytiradi.
"""

import os
import sys
from pathlib import Path

from insightface.app import FaceAnalysis

ALLOWED_MODULES = ["detection", "recognition"]

name, root = sys.argv[1], sys.argv[2]
analyzer = FaceAnalysis(name=name, root=root, allowed_modules=ALLOWED_MODULES)
keep = {Path(model.model_file).resolve() for model in analyzer.models.values()}
model_dir = Path(root) / "models" / name
for path in model_dir.glob("*.onnx"):
    if path.resolve() not in keep:
        print(f"o'chirildi: {path.name}")
        path.unlink()
for archive in (Path(root) / "models").glob("*.zip"):
    archive.unlink()
print("qoldi:", sorted(os.listdir(model_dir)))
