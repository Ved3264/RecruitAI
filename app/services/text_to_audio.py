import os
import uuid
import streamlit as st
import requests
from google.oauth2 import service_account
from googleapiclient.discovery import build
from datetime import datetime, timedelta
from dotenv import load_dotenv
import tempfile
import matplotlib.pyplot as plt
from fpdf import FPDF
from tenacity import retry, stop_after_attempt, wait_exponential
import socket
from googleapiclient.errors import HttpError

# Load environment variables
load_dotenv()

# Configure page settings
st.set_page_config(
    page_title="RecruitFlow",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.title("RecruitFlow 🚀")

# --- Configuration for Google Calendar API ---
CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_PATH", "./app/templates/credential.json")
CALENDAR_ID = 'primary'
SCOPES = ['https://www.googleapis.com/auth/calendar.events']

# Helper functions
def sanitize_text(text):
    """Clean text for PDF generation to avoid encoding issues"""
    if not text:
        return ""
    replacements = {
        '\u2013': '-',
        '\u2014': '-',
        '\u2018': "'",
        '\u2019': "'",
        '\u201c': '"',
        '\u201d': '"',
    }
    for unicode_char, replacement in replacements.items():
        text = text.replace(unicode_char, replacement)
    return text.encode('latin-1', 'ignore').decode('latin-1')

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
def send_email_with_retry(payload):
    """Retry mechanism for email sending"""
    try:
        socket.gethostbyname('smtp.gmail.com')
        return requests.post(
            "http://localhost:8000/api/send-email/",
            json=payload,
            timeout=10
        )
    except socket.gaierror:
        raise ConnectionError("DNS resolution failed. Check your internet connection.")
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"Network error: {str(e)}")

def send_email_notification(email_type, email, name, score, reason=None, interview_dt=None, meet_link=None):
    """Send email notification to candidate"""
    try:
        if email_type == "Acceptance":
            subject = "Interview Invitation from RecruitFlow"
            if interview_dt:
                body = f"""
Dear {name},

Congratulations! We would like to invite you for an interview.

**Date:** {interview_dt.strftime('%A, %B %d, %Y')}
**Time:** {interview_dt.strftime('%I:%M %p')}
**Meeting Link:** {meet_link}

Best regards,
RecruitFlow Team
"""
        # ... (other email types)
        payload = {"to": email, "subject": subject, "body": body}
        send_email_with_retry(payload)
    except Exception as e:
        st.error(f"Failed to send email: {e}")

def create_google_meet_event(
    summary: str,
    description: str,
    start_time: str,  # 'YYYY-MM-DDTHH:MM:SS'
    end_time: str,    # 'YYYY-MM-DDTHH:MM:SS'
    time_zone: str = 'Asia/Kolkata',
    attendees_emails: list = None
):
    """
    Creates a Google Calendar event with a Google Meet conference.
    Returns: (meet_link, error_message)
    """
    try:
        if not os.path.exists(CREDENTIALS_FILE):
            return None, f"Credentials file not found at '{CREDENTIALS_FILE}'."

        creds = service_account.Credentials.from_service_account_file(
            CREDENTIALS_FILE, scopes=SCOPES
        )
        service = build('calendar', 'v3', credentials=creds)

        attendees = [{'email': email} for email in attendees_emails] if attendees_emails else []

        event = {
            'summary': summary,
            'description': description,
            'start': {'dateTime': start_time, 'timeZone': time_zone},
            'end': {'dateTime': end_time, 'timeZone': time_zone},
            'conferenceDataVersion': 1,
            'conferenceData': {
                'createRequest': {
                    'requestId': f"{datetime.now().timestamp()}-meet",  # fixed import usage
                    'conferenceSolutionKey': {'type': 'hangoutsMeet'}
                }
            },
            'attendees': attendees,
        }

        created_event = service.events().insert(
            calendarId=CALENDAR_ID,
            body=event,
            conferenceDataVersion=1
        ).execute()

        meet_link = None
        conference = created_event.get('conferenceData', {})
        for entry in conference.get('entryPoints', []):
            if entry.get('entryPointType') == 'video':
                meet_link = entry.get('uri')
                break

        return meet_link, None

    except HttpError as e:
        return None, f"Google API Error: {e}"
    except Exception as e:
        return None, str(e)

# Example usage in Streamlit
if st.button("Create Meet Event"):
    summary = st.text_input("Meeting Title")
    description = st.text_area("Description")
    start_time = st.text_input("Start Time (YYYY-MM-DDTHH:MM:SS)")
    end_time = st.text_input("End Time (YYYY-MM-DDTHH:MM:SS)")
    emails = st.text_input("Attendee Emails (comma-separated)").split(',')

    meet_link, error = create_google_meet_event(
        summary, description, start_time, end_time, attendees_emails=emails
    )
    if error:
        st.error(error)
    else:
        st.success(f"Meet link created: {meet_link}")
