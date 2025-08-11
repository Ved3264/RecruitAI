import os, shutil, subprocess, uuid
from fastapi import UploadFile, HTTPException
from pathlib import Path
from app.core.config import UPLOAD_DIR

ALLOWED_EXTENSIONS = [".pdf", ".docx"]

def save_upload_file(upload_file: UploadFile) -> str:
    ext = Path(upload_file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are allowed.")
    
    unique_name = f"{uuid.uuid4()}{ext}"
    full_path = os.path.join(UPLOAD_DIR, unique_name)

    with open(full_path, "wb") as buffer:
        shutil.copyfileobj(upload_file.file, buffer)

    if ext == ".docx":
        subprocess.run(["libreoffice", "--headless", "--convert-to", "pdf", "--outdir", UPLOAD_DIR, full_path], check=True)
        os.remove(full_path)
        full_path = str(Path(full_path).with_suffix(".pdf"))

    return full_path
