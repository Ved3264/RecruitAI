import os
import streamlit as st
import datetime as dt
import pytz
import plotly.graph_objects as go
from fpdf import FPDF
import base64
from dotenv import load_dotenv
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.errors import HttpError
import requests
import socket
from tenacity import retry, stop_after_attempt, wait_exponential
import tempfile

# Load environment variables
load_dotenv()

st.set_page_config(page_title="📅 Interview Dashboard", layout="wide")
st.title("🚀 Interview Scheduling Dashboard")

# OAuth 2.0 Configuration
CLIENT_SECRETS_FILE = './app/templates/credential.json'
SCOPES = ['https://www.googleapis.com/auth/calendar.events.readonly', 'https://www.googleapis.com/auth/calendar.events']
TOKEN_FILE = 'token.json'

# Initialize session state for feedback reports
if 'feedback_reports' not in st.session_state:
    st.session_state.feedback_reports = {}
if 'show_feedback_form' not in st.session_state:
    st.session_state.show_feedback_form = False
if 'selected_event_id' not in st.session_state:
    st.session_state.selected_event_id = None

# Advanced CSS with simplified report-container
st.markdown("""
<style>
    :root {
        --primary-color: #2a9df4;
        --secondary-color: #1d3557;
        --accent-color: #ff7e5f;
        --light-bg: #f9fbfc;
        --card-bg: #ffffff;
        --text-color: #333;
        --border-radius: 12px;
        --box-shadow: 0 6px 12px rgba(0,0,0,0.05);
    }
    
    body {
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        background-color: var(--light-bg);
        color: var(--text-color);
        line-height: 1.6;
    }
    
    .card {
        background-color: var(--card-bg);
        border-left: 6px solid var(--primary-color);
        border-radius: var(--border-radius);
        padding: 24px 30px;
        margin: 20px 0;
        box-shadow: var(--box-shadow);
        transition: all 0.3s ease;
    }
    
    .card:hover {
        transform: translateY(-5px);
        box-shadow: 0 12px 20px rgba(0,0,0,0.1);
    }
    
    .card h3 {
        font-size: 1.5rem;
        margin-bottom: 15px;
        color: var(--secondary-color);
        border-bottom: 2px solid var(--primary-color);
        padding-bottom: 8px;
    }
    
    .label {
        font-weight: 600;
        color: var(--secondary-color);
        margin-right: 8px;
    }
    
    .value {
        color: var(--text-color);
    }
    
    .meet-link a {
        color: var(--primary-color);
        text-decoration: none;
        font-weight: 600;
        transition: all 0.2s ease;
    }
    
    .meet-link a:hover {
        color: var(--accent-color);
        text-decoration: underline;
    }
    
    .badge {
        display: inline-block;
        background: rgba(42, 157, 244, 0.1);
        color: var(--primary-color);
        font-size: 0.85rem;
        padding: 4px 12px;
        border-radius: 20px;
        margin: 4px;
        border: 1px solid rgba(42, 157, 244, 0.3);
    }
    
    .feedback-form {
        background-color: var(--card-bg);
        padding: 25px;
        border-radius: var(--border-radius);
        margin: 20px 0;
        box-shadow: var(--box-shadow);
        border-left: 4px solid var(--accent-color);
    }
    
    .stButton>button {
        background-color: var(--primary-color);
        color: white;
        border-radius: var(--border-radius);
        padding: 10px 20px;
        border: none;
        font-weight: 600;
        transition: all 0.2s ease;
    }
    
    .stButton>button:hover {
        background-color: var(--secondary-color);
        transform: translateY(-2px);
    }
    
    .report-container {
        background-color: var(--card-bg);
        padding: 25px;
        border-radius: var(--border-radius);
        margin: 20px 0;
        box-shadow: var(--box-shadow);
        border-left: 4px solid #4CAF50;
        display: block;
        visibility: visible;
    }
    
    .skill-meter {
        height: 10px;
        background: #e0e0e0;
        border-radius: 5px;
        margin: 5px 0 15px;
        overflow: hidden;
    }
    
    .skill-meter-fill {
        height: 100%;
        background: linear-gradient(90deg, #4CAF50, #8BC34A);
        border-radius: 5px;
    }
    
    .download-btn {
        background-color: #4CAF50 !important;
        margin-top: 20px;
    }
    
    .download-btn:hover {
        background-color: #388E3C !important;
    }
    
    .section-title {
        color: var(--secondary-color);
        font-size: 1.2rem;
        margin: 20px 0 10px;
        padding-bottom: 5px;
        border-bottom: 1px solid #eee;
    }
    
    .locked-btn {
        opacity: 0.6;
        cursor: not-allowed;
    }
</style>
""", unsafe_allow_html=True)

def get_authenticated_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        except ValueError as e:
            st.error(f"Error loading credentials: {e}")
            os.unlink(TOKEN_FILE)
            return get_authenticated_service()
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:
                st.error(f"Error refreshing credentials: {e}")
                os.unlink(TOKEN_FILE)
                return get_authenticated_service()
        else:
            try:
                flow = InstalledAppFlow.from_client_secrets_file(
                    CLIENT_SECRETS_FILE, 
                    SCOPES,
                    redirect_uri='urn:ietf:wg:oauth:2.0:oob'
                )
                creds = flow.run_local_server(port=0)
                with open(TOKEN_FILE, 'w') as token:
                    token.write(creds.to_json())
            except Exception as e:
                st.error(f"Authentication failed: {e}")
                return None
    return build('calendar', 'v3', credentials=creds)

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

def sanitize_text(text):
    """Clean text for PDF generation to avoid encoding issues"""
    if not text:
        return ""
    replacements = {
        '\u2013': '-', '\u2014': '-',
        '\u2018': "'", '\u2019': "'",
        '\u201c': '"', '\u201d': '"',
    }
    for unicode_char, replacement in replacements.items():
        text = text.replace(unicode_char, replacement)
    return text.encode('latin-1', 'ignore').decode('latin-1')

def send_feedback_report_email(report_data, pdf_output):
    """Send feedback report as a PDF attachment to specified email"""
    try:
        candidate_name = report_data.get('candidate_name', 'N/A')
        subject = f"Interview Feedback Report for {candidate_name}"
        body = f"""
        <html>
        <body>
            <p>Dear Team,</p>
            <p>Please find attached the interview feedback report for {candidate_name}.</p>
            <p>Details:</p>
            <ul>
                <li><strong>Position:</strong> {report_data.get('position', 'N/A')}</li>
                <li><strong>Interviewer:</strong> {report_data.get('interviewer', 'N/A')}</li>
                <li><strong>Date:</strong> {report_data.get('date', 'N/A')}</li>
                <li><strong>Overall Score:</strong> {report_data.get('overall_score', 0)}/100</li>
            </ul>
            <p>Best regards,<br>
            RecruitFlow Team</p>
        </body>
        </html>
        """
        payload = {
            "to": "vedp.expert@gmail.com",
            "subject": subject,
            "body": body,
            "is_html": True,
            "attachment": {
                "filename": f"Interview_Report_{candidate_name}.pdf",
                "content": base64.b64encode(pdf_output).decode('ascii'),
                "mime_type": "application/pdf"
            }
        }
        response = send_email_with_retry(payload)
        if response.status_code == 200:
            return True, None
        return False, response.text
    except Exception as e:
        return False, str(e)

def send_meeting_update_email(event_title, attendees, new_start_dt, duration, meet_link, action="updated"):
    """Send email notification for meeting update or cancellation"""
    try:
        subject = f"Interview {action.capitalize()} - {event_title}"
        if action == "updated":
            body = f"""
            <html>
            <body>
                <p>Dear Team,</p>
                <p>The interview "{event_title}" has been {action}.</p>
                <h3>New Interview Details:</h3>
                <p><strong>Date:</strong> {new_start_dt.strftime('%A, %B %d, %Y')}</p>
                <p><strong>Time:</strong> {new_start_dt.strftime('%I:%M %p')}</p>
                <p><strong>Duration:</strong> {duration} minutes</p>
                <p><strong>Meeting Link:</strong> <a href="{meet_link}">{meet_link}</a></p>
                <p>Best regards,<br>
                RecruitFlow Team</p>
            </body>
            </html>
            """
        else:
            body = f"""
            <html>
            <body>
                <p>Dear Team,</p>
                <p>The interview "{event_title}" has been cancelled.</p>
                <p>Best regards,<br>
                RecruitFlow Team</p>
            </body>
            </html>
            """
        payload = {
            "to": ", ".join(attendees + ["vedp.expert@gmail.com"]),
            "subject": subject,
            "body": body,
            "is_html": True
        }
        response = send_email_with_retry(payload)
        if response.status_code == 200:
            return True, None
        return False, response.text
    except Exception as e:
        return False, str(e)

def list_upcoming_events(max_results=20):
    try:
        service = get_authenticated_service()
        if not service:
            st.error("Failed to authenticate with Google Calendar")
            return []
            
        now = dt.datetime.utcnow().isoformat() + 'Z'
        events_result = service.events().list(
            calendarId='primary',
            timeMin=now,
            maxResults=max_results,
            singleEvents=True,
            orderBy='startTime'
        ).execute()
        return events_result.get('items', [])
    except HttpError as error:
        st.error(f"Google Calendar API error: {error}")
        return []
    except Exception as e:
        st.error(f"Unexpected error: {e}")
        return []

def create_gauge_chart(score):
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=score,
        domain={'x': [0, 1], 'y': [0, 1]},
        title={'text': "Overall Score", 'font': {'size': 24}},
        gauge={
            'axis': {'range': [None, 100], 'tickwidth': 1, 'tickcolor': "darkblue"},
            'bar': {'color': "#2a9df4"},
            'bgcolor': "white",
            'borderwidth': 2,
            'bordercolor': "gray",
            'steps': [
                {'range': [0, 50], 'color': "#ffcdd2"},
                {'range': [50, 70], 'color': "#ffe0b2"},
                {'range': [70, 100], 'color': "#c8e6c9"}
            ],
            'threshold': {
                'line': {'color': "red", 'width': 4},
                'thickness': 0.75,
                'value': score
            }
        }
    ))
    fig.update_layout(
        height=300,
        margin=dict(l=50, r=50, b=50, t=50, pad=4),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#333")
    )
    return fig

def create_pdf_report(report_data):
    class PDF(FPDF):
        def __init__(self):
            super().__init__()
            self.set_auto_page_break(auto=True, margin=15)

    pdf = PDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    
    # Title
    pdf.set_font("Arial", 'B', 16)
    pdf.cell(200, 10, txt="Interview Feedback Report", ln=1, align='C')
    pdf.ln(10)
    
    # Candidate Info
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(200, 10, txt="Candidate Information", ln=1)
    pdf.set_font("Arial", size=12)
    pdf.cell(200, 10, txt=f"Name: {sanitize_text(report_data.get('candidate_name', 'N/A'))}", ln=1)
    pdf.cell(200, 10, txt=f"Position: {sanitize_text(report_data.get('position', 'N/A'))}", ln=1)
    pdf.cell(200, 10, txt=f"Interviewer: {sanitize_text(report_data.get('interviewer', 'N/A'))}", ln=1)
    pdf.cell(200, 10, txt=f"Date: {report_data.get('date', 'N/A')}", ln=1)
    pdf.ln(10)
    
    # Skills Evaluation
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(200, 10, txt="Skills Evaluation", ln=1)
    pdf.set_font("Arial", size=12)
    
    for skill, score in report_data.get('scores', {}).items():
        pdf.cell(100, 10, txt=f"{sanitize_text(skill)}:", ln=0)
        pdf.cell(50, 10, txt=f"{score}/10", ln=1)
        pdf.cell(0, 5, ln=1)
        pdf.cell(score*2, 5, border=1, fill=True)
        pdf.cell(0, 5, ln=1)
        pdf.ln(2)
    
    # Overall Score
    pdf.ln(5)
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(200, 10, txt=f"Overall Score: {report_data.get('overall_score', 0)}/100", ln=1)
    pdf.ln(10)
    
    # Feedback
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(200, 10, txt="Feedback", ln=1)
    pdf.set_font("Arial", size=12)
    feedback = report_data.get('feedback', 'No feedback provided.')
    pdf.multi_cell(0, 10, txt=sanitize_text(feedback))
    pdf.ln(5)
    
    # Recommendations
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(200, 10, txt="Recommendations", ln=1)
    pdf.set_font("Arial", size=12)
    recommendations = report_data.get('recommendations', 'No recommendations provided.')
    pdf.multi_cell(0, 10, txt=sanitize_text(recommendations))
    
    return pdf.output(dest='S').encode('latin-1')

def display_interview_report(report_data):
    with st.container():
        st.markdown("""<div class="report-container">""", unsafe_allow_html=True)
        
        st.markdown(f"### 📊 Interview Feedback Report: {report_data.get('candidate_name', '')}")
        
        col1, col2 = st.columns([1, 2])
        
        with col1:
            st.markdown("#### 🧑‍💼 Candidate Details")
            st.markdown(f"**Name:** {report_data.get('candidate_name', 'N/A')}")
            st.markdown(f"**Position:** {report_data.get('position', 'N/A')}")
            st.markdown(f"**Interviewer:** {report_data.get('interviewer', 'N/A')}")
            st.markdown(f"**Date:** {report_data.get('date', 'N/A')}")
            
            st.markdown("#### ⭐ Skills Evaluation")
            for skill, score in report_data.get('scores', {}).items():
                st.markdown(f"**{skill}:** {score}/10")
                st.markdown(f"""
                <div class="skill-meter">
                    <div class="skill-meter-fill" style="width:{score*10}%"></div>
                </div>
                """, unsafe_allow_html=True)
        
        with col2:
            st.plotly_chart(create_gauge_chart(report_data.get('overall_score', 0)), use_container_width=True)
            
            st.markdown("#### 📝 Feedback")
            st.markdown(f"""<div style="background-color: #f5f5f5; padding: 15px; border-radius: 8px;">{report_data.get('feedback', 'No feedback provided.')}</div>""", unsafe_allow_html=True)
            
            st.markdown("#### 💡 Recommendations")
            st.markdown(f"""<div style="background-color: #f5f5f5; padding: 15px; border-radius: 8px;">{report_data.get('recommendations', 'No recommendations provided.')}</div><br>""", unsafe_allow_html=True)
        
        # PDF Download Button
        pdf_output = create_pdf_report(report_data)
        b64 = base64.b64encode(pdf_output).decode('ascii')
        
        st.download_button(
            label="📄 Download PDF Report",
            data=pdf_output,
            file_name=f"Interview_Report_{report_data.get('candidate_name', '')}.pdf",
            mime="application/pdf",
            key=f"pdf_{report_data.get('event_id', '')}",
            help="Download a PDF version of this report",
            use_container_width=True,
            type="primary"
        )
        
        st.markdown("""</div>""", unsafe_allow_html=True)

def show_feedback_form(event_id, event_title):
    with st.form(key=f'feedback_form_{event_id}'):
        st.markdown(f"""<div class="feedback-form">""", unsafe_allow_html=True)
        
        st.markdown(f"### 📝 Feedback for: {event_title}")
        
        col1, col2 = st.columns(2)
        
        with col1:
            candidate_name = st.text_input("Candidate Name*", key=f"name_{event_id}")
            position = st.text_input("Position Applied For", key=f"position_{event_id}")
        
        with col2:
            interviewer = st.text_input("Interviewer Name*", key=f"interviewer_{event_id}")
            interview_date = st.date_input("Interview Date", key=f"date_{event_id}")
        
        st.markdown("### 🎯 Skills Evaluation (1-10)")
        
        cols = st.columns(4)
        with cols[0]:
            technical_skills = st.slider("Technical Skills", 1, 10, 5, key=f"tech_{event_id}")
        with cols[1]:
            problem_solving = st.slider("Problem Solving", 1, 10, 5, key=f"problem_{event_id}")
        with cols[2]:
            communication = st.slider("Communication", 1, 10, 5, key=f"comm_{event_id}")
        with cols[3]:
            cultural_fit = st.slider("Cultural Fit", 1, 10, 5, key=f"culture_{event_id}")
        
        overall_score = st.slider("Overall Score (1-100)", 1, 100, 50, key=f"overall_{event_id}")
        feedback = st.text_area("Detailed Feedback", key=f"feedback_{event_id}")
        recommendations = st.text_area("Recommendations", key=f"rec_{event_id}")
        
        submitted = st.form_submit_button("✅ Submit Feedback")
        
        if submitted:
            if not candidate_name or not interviewer:
                st.error("Please fill in all required fields (marked with *)")
            else:
                feedback_data = {
                    'event_id': event_id,
                    'event_title': event_title,
                    'candidate_name': candidate_name,
                    'position': position,
                    'interviewer': interviewer,
                    'scores': {
                        'Technical Skills': technical_skills,
                        'Problem Solving': problem_solving,
                        'Communication': communication,
                        'Cultural Fit': cultural_fit
                    },
                    'overall_score': overall_score,
                    'feedback': feedback,
                    'recommendations': recommendations,
                    'date': interview_date.strftime("%Y-%m-%d")
                }
                
                # Update session state
                st.session_state.feedback_reports[event_id] = feedback_data
                st.session_state.show_feedback_form = False
                st.session_state.selected_event_id = None
                
                # Generate and send PDF report
                pdf_output = create_pdf_report(feedback_data)
                success, error = send_feedback_report_email(feedback_data, pdf_output)
                if success:
                    st.success("🎉 Feedback submitted and report sent to vedp.expert@gmail.com!")
                else:
                    st.error(f"Failed to send feedback report: {error}")
                
                st.balloons()
                try:
                    st.rerun()
                except AttributeError:
                    st.experimental_rerun()
        
        st.markdown("""</div>""", unsafe_allow_html=True)

def update_meeting(event_id, new_start_dt, duration, attendees, event_title, description):
    """Update an existing Google Calendar event"""
    try:
        service = get_authenticated_service()
        if not service:
            return None, "Failed to authenticate with Google Calendar"
        
        event = {
            'summary': event_title,
            'description': description,
            'start': {'dateTime': new_start_dt.isoformat(), 'timeZone': 'Asia/Kolkata'},
            'end': {'dateTime': (new_start_dt + dt.timedelta(minutes=duration)).isoformat(), 'timeZone': 'Asia/Kolkata'},
            'attendees': [{'email': email} for email in attendees] if attendees else [],
            'conferenceData': {
                'createRequest': {
                    'requestId': f"{dt.datetime.now().timestamp()}-meet",
                    'conferenceSolutionKey': {'type': 'hangoutsMeet'}
                }
            },
            'reminders': {
                'useDefault': False,
                'overrides': [
                    {'method': 'email', 'minutes': 24 * 60},
                    {'method': 'popup', 'minutes': 10},
                ],
            },
        }

        updated_event = service.events().update(
            calendarId='primary',
            eventId=event_id,
            body=event,
            conferenceDataVersion=1,
            sendUpdates='all'
        ).execute()

        meet_link = None
        if 'conferenceData' in updated_event:
            for entry in updated_event['conferenceData'].get('entryPoints', []):
                if entry.get('entryPointType') == 'video':
                    meet_link = entry.get('uri')
                    break

        return meet_link, None
    except HttpError as error:
        error_details = error.content.decode()
        return None, f"Google Calendar API error: {error_details}"
    except Exception as e:
        return None, f"An unexpected error occurred: {str(e)}"

def cancel_meeting(event_id):
    """Cancel a Google Calendar event"""
    try:
        service = get_authenticated_service()
        if not service:
            return False, "Failed to authenticate with Google Calendar"
        
        service.events().delete(
            calendarId='primary',
            eventId=event_id,
            sendUpdates='all'
        ).execute()
        return True, None
    except HttpError as error:
        error_details = error.content.decode()
        return False, f"Google Calendar API error: {error_details}"
    except Exception as e:
        return False, f"An unexpected error occurred: {str(e)}"

# Feedback button and dropdown at the top
events = list_upcoming_events()
if events:
    event_options = {event.get('summary', 'No Title'): event.get('id') for event in events}
    selected_event = st.selectbox("Select Interview for Feedback", options=["Select an event"] + list(event_options.keys()))
    if st.button("📝 Provide Feedback") and selected_event != "Select an event":
        st.session_state.show_feedback_form = True
        st.session_state.selected_event_id = event_options[selected_event]

# Show feedback form if triggered
if st.session_state.show_feedback_form and st.session_state.selected_event_id:
    event_title = next((event.get('summary', 'No Title') for event in events if event.get('id') == st.session_state.selected_event_id), 'No Title')
    show_feedback_form(st.session_state.selected_event_id, event_title)

# Display meetings
if not events:
    st.success("✅ No upcoming interviews scheduled.")
else:
    for event in events:
        start = event['start'].get('dateTime', event['start'].get('date'))
        start_dt = dt.datetime.fromisoformat(start.replace('Z', '+00:00')).astimezone(pytz.timezone('Asia/Kolkata'))

        title = event.get('summary', 'No Title')
        event_id = event.get('id', '')
        attendees = [att.get('email') for att in event.get('attendees', [])] if 'attendees' in event else []
        meet_link = None
        description = event.get('description', '')

        if 'conferenceData' in event:
            for entry in event['conferenceData'].get('entryPoints', []):
                if entry.get('entryPointType') == 'video':
                    meet_link = entry.get('uri')
                    break

        date_str = start_dt.strftime('%A, %d %B %Y')
        time_str = start_dt.strftime('%I:%M %p')

        st.markdown(f"""
        <div class="card">
            <h3>📌 {title}</h3>
            <p><span class="label">📅 Date:</span> <span class="value">{date_str}</span></p>
            <p><span class="label">🕒 Time:</span> <span class="value">{time_str}</span></p>
            {"<p><span class='label'>👥 Attendees:</span> " + " ".join(f"<span class='badge'>{email}</span>" for email in attendees) + "</p>" if attendees else ""}
            {f'<p class="meet-link"><span class="label">🔗 Meet:</span> <a href="{meet_link}" target="_blank">{meet_link}</a></p>' if meet_link else ""}
        </div>
        """, unsafe_allow_html=True)

        # Meeting management section
        st.markdown("### Manage Meeting")
        col1, col2 = st.columns(2)

        with col1:
            with st.form(key=f'update_form_{event_id}'):
                new_date = st.date_input("New Date", value=start_dt.date(), key=f"new_date_{event_id}")
                new_time = st.time_input("New Time", value=start_dt.time(), key=f"new_time_{event_id}")
                duration = st.selectbox("Duration (minutes)", [30, 45, 60], key=f"duration_{event_id}")
                submit_update = st.form_submit_button("Update Meeting")

                if submit_update:
                    new_start_dt = dt.datetime.combine(new_date, new_time)
                    if new_start_dt <= dt.datetime.now(pytz.timezone('Asia/Kolkata')):
                        st.warning("Please select a future date/time")
                    else:
                        meet_link, error = update_meeting(event_id, new_start_dt, duration, attendees, title, description)
                        if meet_link:
                            success, email_error = send_meeting_update_email(title, attendees, new_start_dt, duration, meet_link, action="updated")
                            if success:
                                st.success(f"Meeting updated successfully! Notification sent.")
                            else:
                                st.error(f"Meeting updated, but failed to send notification: {email_error}")
                            st.info(f"New Google Meet Link: {meet_link}")
                            try:
                                st.rerun()
                            except AttributeError:
                                st.experimental_rerun()
                        else:
                            st.error(f"Failed to update meeting: {error}")

        with col2:
            if st.button("❌ Cancel Meeting", key=f"cancel_{event_id}"):
                success, error = cancel_meeting(event_id)
                if success:
                    success_email, email_error = send_meeting_update_email(title, attendees, None, None, None, action="cancelled")
                    if success_email:
                        st.success("Meeting cancelled successfully! Notification sent.")
                    else:
                        st.error(f"Meeting cancelled, but failed to send notification: {email_error}")
                    try:
                        st.rerun()
                    except AttributeError:
                        st.experimental_rerun()
                else:
                    st.error(f"Failed to cancel meeting: {error}")

        # Show report if feedback exists
        if event_id in st.session_state.feedback_reports:
            display_interview_report(st.session_state.feedback_reports[event_id])