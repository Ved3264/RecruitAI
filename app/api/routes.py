from fastapi import APIRouter, HTTPException, UploadFile, Form
from app.services.file_service import save_upload_file
from app.agents.score_chain import resume_score,generate_resume_improvements, extract_resume_info, generate_interview_questions
from pydantic import BaseModel, EmailStr
import smtplib
from email.message import EmailMessage
import os

router = APIRouter()

@router.post("/upload/")
async def upload(file: UploadFile):
    path = save_upload_file(file)
    return {"stored_path": path}

@router.post("/process/")
async def process(cv_path: str = Form(...), requirement_path: str = Form(...)):
    result = resume_score(requirement_path, cv_path)
    return result

@router.post("/generate_resume_improvements/")
async def generate_improvements(cv_path: str = Form(...), requirement_path: str = Form(...)):
    improvements = generate_resume_improvements(requirement_path, cv_path)
    return improvements

@router.post("/extract_resume_info/")
async def extract_info(cv_path: str = Form(...)):
    info = extract_resume_info(cv_path)
    return info

@router.post("/generate_questions/")
async def generate_questions(cv_path: str = Form(...), requirement_path: str = Form(...)):
    questions = generate_interview_questions(requirement_path, cv_path)
    return {"questions": questions}

EMAIL_HOST = os.getenv("EMAIL_HOST")
EMAIL_PORT = int(os.getenv("EMAIL_PORT"))
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")

class EmailSchema(BaseModel):
    to: EmailStr
    subject: str
    body: str
    is_html: bool = False

@router.post("/send-email/")
async def send_email(data: EmailSchema):
    try:
        print("EMAIL_HOST:", EMAIL_HOST)
        print("EMAIL_USERNAME:", EMAIL_USERNAME)
        msg = EmailMessage()
        msg["Subject"] = data.subject
        msg["From"] = EMAIL_USERNAME
        msg["To"] = data.to

        if data.is_html:
            msg.add_alternative(data.body, subtype="html")
        else:
            msg.set_content(data.body)

        with smtplib.SMTP(EMAIL_HOST, EMAIL_PORT) as smtp:
            smtp.starttls()
            smtp.login(EMAIL_USERNAME, EMAIL_PASSWORD)
            smtp.send_message(msg)

        return {"message": "Email sent successfully."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))