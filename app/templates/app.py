import os
import uuid
import streamlit as st
import requests
import datetime as dt
from dotenv import load_dotenv
import tempfile
import matplotlib.pyplot as plt
from fpdf import FPDF
from tenacity import retry, stop_after_attempt, wait_exponential
import socket
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.errors import HttpError

# Load environment variables
load_dotenv()

# Configure page settings
st.set_page_config(
    page_title="RecruitFlow",
    layout="wide",
    initial_sidebar_state="expanded"
)
st.title("RecruitFlow 🚀")

CLIENT_SECRETS_FILE = './app/templates/credential.json'  # Your OAuth client secret file
TOKEN_FILE = './tokens.json'  # Store this in a persistent path
SCOPES = ['https://www.googleapis.com/auth/calendar.events']


# Custom CSS for clean interface
st.markdown("""
<style>
    .candidate-card {
        padding: 15px;
        margin-bottom: 8px;
        background-color: white;
    }
    .selected-candidate {
        background-color: #e6f3ff;
    }
    .question-box {
        background-color: #f8f9fa;
        border-radius: 5px;
        padding: 10px;
        margin: 5px 0;
    }
    .score-high {
        color: #28a745;
        font-weight: bold;
    }
    .score-medium {
        color: #ffc107;
        font-weight: bold;
    }
    .score-low {
        color: #dc3545;
        font-weight: bold;
    }
</style>
""", unsafe_allow_html=True)
def get_authenticated_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
            if not creds.valid:
                if creds.expired and creds.refresh_token:
                    try:
                        creds.refresh(Request())
                        with open(TOKEN_FILE, 'w') as token:
                            token.write(creds.to_json())
                    except Exception as e:
                        st.error(f"Error refreshing credentials: {e}")
                        os.unlink(TOKEN_FILE)
                        return get_authenticated_service()
                else:
                    st.warning("Invalid credentials found. Re-authenticating...")
                    os.unlink(TOKEN_FILE)
                    return get_authenticated_service()
        except ValueError as e:
            st.error(f"Error loading credentials: {e}")
            os.unlink(TOKEN_FILE)
            return get_authenticated_service()
    
    if not creds or not creds.valid:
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
    
    try:
        service = build('calendar', 'v3', credentials=creds)
        return service
    except Exception as e:
        st.error(f"Failed to build calendar service: {e}")
        return None

# Helper functions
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
                <html>
                <body>
                    <p>Dear {name},</p>
                    <p>Congratulations! We would like to invite you for an interview.</p>

                    <h3>Interview Details:</h3>
                    <p><strong>Date:</strong> {interview_dt.strftime('%A, %B %d, %Y')}</p>
                    <p><strong>Time:</strong> {interview_dt.strftime('%I:%M %p')}</p>
                    <p><strong>Meeting Link:</strong> <a href="{meet_link}">{meet_link}</a></p>

                    <p>Best regards,<br>
                    RecruitFlow Team</p>
                </body>
                </html>
                """
                is_html = True
            else:
                body = f"""Dear {name},\n\nCongratulations! Your resume scored {score}/100, and you've been selected for the next stage.\n\nBest regards,\nRecruitFlow Team"""
                is_html = False
        else:
            subject = "Application Status Update from RecruitFlow"
            body = f"""Dear {name},\n\nThank you for applying. Your resume scored {score}/100, and we won't be moving forward.\n\nReason: {reason}\n\nBest regards,\nRecruitFlow Team"""
            is_html = False

        payload = {
            "to": email,
            "subject": subject,
            "body": body,
            "is_html": is_html
        }

        response = send_email_with_retry(payload)
        if response.status_code == 200:
            return True, None
        return False, response.text
    except Exception as e:
        return False, str(e)

def generate_score_badge(score):
    """Generate colored score badge"""
    if score >= 70:
        return f'<span class="score-high">{score}/100</span>'
    elif score >= 40:
        return f'<span class="score-medium">{score}/100</span>'
    return f'<span class="score-low">{score}/100</span>'

def get_interview_key(original_idx):
    """Generate unique key for interview scheduling"""
    return f"interview_{original_idx}"

def create_google_meet_event(
    summary: str,
    description: str,
    start_time: str,
    end_time: str,
    time_zone: str = 'Asia/Kolkata',
    attendees_emails: list = None
):
    """Create Google Calendar event with Meet link using OAuth 2.0"""
    try:
        service = get_authenticated_service()
        
        event = {
            'summary': summary,
            'description': description,
            'start': {'dateTime': start_time, 'timeZone': time_zone},
            'end': {'dateTime': end_time, 'timeZone': time_zone},
            'attendees': [{'email': email} for email in attendees_emails] if attendees_emails else [],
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

        created_event = service.events().insert(
            calendarId='primary',
            body=event,
            conferenceDataVersion=1,
            sendUpdates='all'  # Send notifications to attendees
        ).execute()

        # Extract Meet link
        meet_link = None
        if 'conferenceData' in created_event:
            for entry in created_event['conferenceData'].get('entryPoints', []):
                if entry.get('entryPointType') == 'video':
                    meet_link = entry.get('uri')
                    break

        return meet_link, None

    except HttpError as error:
        error_details = error.content.decode()
        return None, f"Google Calendar API error: {error_details}"
    except Exception as e:
        return None, f"An unexpected error occurred: {str(e)}"

# Initialize session state
if "step" not in st.session_state:
    st.session_state.step = 1
    st.session_state.cv_uploaded = []
    st.session_state.req_uploaded = None
    st.session_state.results = []
    st.session_state.resume_infos = []
    st.session_state.selected_candidates = set()
    st.session_state.generated_questions = {}
    st.session_state.interview_times = {}

# Sidebar - Candidate Summaries
with st.sidebar:
    st.header("📋 Candidate Summaries")
    if st.session_state.get("resume_infos"):
        for idx, info in enumerate(st.session_state.resume_infos):
            score = st.session_state.results[idx].get("score", 0) if idx < len(st.session_state.results) else 0
            with st.expander(f"{info.get('name', f'Candidate {idx+1}')} - {score}/100"):
                st.markdown(f"**Email:** {info.get('email', 'Not available')}")
                if "name" in info:
                    st.markdown(f"**🧑 Name:** {info['name']}")
                if "email" in info:
                    st.markdown(f"**📧 Email:** {info['email']}")
                if "phone" in info:
                    st.markdown(f"**📞 Phone:** {info['phone']}")
                if "skills" in info and isinstance(info["skills"], list):
                    st.markdown("**🛠️ Skills:**")
                    st.markdown("\n".join([f"- {skill}" for skill in info["skills"]]))
                if "unique_points" in info and isinstance(info["unique_points"], list):
                    st.markdown("**✨ Uniqueness:**")
                    st.markdown("\n".join([f"- {pt}" for pt in info["unique_points"]]))
                if "higher_education" in info and isinstance(info["higher_education"], list):
                    st.markdown("**🎓 Higher Education:**")
                    for edu in info["higher_education"]:
                        degree = edu.get("degree", "")
                        field = edu.get("field", "")
                        institution = edu.get("institution", "")
                        year = edu.get("year", "")
                        st.markdown(f"- **{degree} in {field}**, {institution} ({year})")

                if "education_score" in info:
                    score = info["education_score"]
                    st.markdown(f"**📈 Education Score:** `{score}`")
                    if score >= 80:
                        st.success("Excellent Education")
                    elif score >= 60:
                        st.warning("Moderate Education")
                    else:
                        st.error("Weak Education Background")
        else:
            st.info("Upload a resume to see extracted details here.")

# Step 1: Upload Resumes
if st.session_state.step == 1:
    st.header("📁 Step 1: Upload Resumes")
    st.markdown("Upload multiple candidate resumes in PDF or DOCX format.")

    cv_files = st.file_uploader(
        "Choose files",
        type=["pdf", "docx"],
        accept_multiple_files=True,
        key="resume_uploader"
    )

    if cv_files and st.button("Process Resumes", key="process_resumes"):
        st.session_state.cv_uploaded = []
        st.session_state.resume_infos = []

        with st.spinner("Processing resumes..."):
            progress_bar = st.progress(0)
            total_files = len(cv_files)

            for i, cv_file in enumerate(cv_files):
                try:
                    response = requests.post(
                        "http://localhost:8000/api/upload/",
                        files={"file": (cv_file.name, cv_file, cv_file.type)}
                    )

                    if response.status_code == 200:
                        st.session_state.cv_uploaded.append(response.json()["stored_path"])

                        extract_res = requests.post(
                            "http://localhost:8000/api/extract_resume_info/",
                            data={"cv_path": response.json()["stored_path"]}
                        )

                        if extract_res.status_code == 200:
                            st.session_state.resume_infos.append(extract_res.json())

                    progress_bar.progress((i + 1) / total_files)
                except Exception as e:
                    st.error(f"Error processing {cv_file.name}: {str(e)}")

            progress_bar.empty()

        if st.session_state.cv_uploaded:
            st.session_state.step = 2
            st.rerun()

# Step 2: Upload Job Requirements
elif st.session_state.step == 2:
    st.header("📋 Step 2: Upload Job Requirements")
    st.markdown("Upload the job description or requirements document.")

    req_file = st.file_uploader(
        "Choose file",
        type=["pdf", "docx"],
        key="req_uploader"
    )

    if req_file and st.button("Match Resumes", key="match_resumes"):
        with st.spinner("Processing job requirements..."):
            try:
                response = requests.post(
                    "http://localhost:8000/api/upload/",
                    files={"file": (req_file.name, req_file, req_file.type)}
                )

                if response.status_code == 200:
                    st.session_state.req_uploaded = response.json()["stored_path"]
                    st.session_state.results = []

                    progress_bar = st.progress(0)
                    total_resumes = len(st.session_state.cv_uploaded)

                    for i, cv_path in enumerate(st.session_state.cv_uploaded):
                        process_res = requests.post(
                            "http://localhost:8000/api/process/",
                            data={
                                "cv_path": cv_path,
                                "requirement_path": st.session_state.req_uploaded,
                            },
                        )

                        if process_res.status_code == 200:
                            st.session_state.results.append(process_res.json())

                        progress_bar.progress((i + 1) / total_resumes)

                    progress_bar.empty()

                    if st.session_state.results:
                        st.session_state.step = 3
                        st.rerun()
            except Exception as e:
                st.error(f"Error processing requirements: {str(e)}")

# Step 3: Results with Multiple Selection
elif st.session_state.step == 3:
    st.header("📊 Evaluation Results")
    results = st.session_state.get("results", [])
    resume_infos = st.session_state.get("resume_infos", [])

    if "selected_candidates" not in st.session_state:
        st.session_state.selected_candidates = set()

    # Sorting and filtering controls
    st.markdown("### Filter & Sort Candidates")
    col1, col2, col3 = st.columns(3)

    with col1:
        sort_option = st.selectbox(
            "Sort by",
            ["Score (High-Low)", "Score (Low-High)", "Name (A-Z)", "Name (Z-A)"],
            key="sort_option"
        )

    with col2:
        min_score = st.slider(
            "Minimum score",
            0, 100, 40,
            key="min_score_filter"
        )

    with col3:
        st.markdown("<br>", unsafe_allow_html=True)

    # Selection controls
    st.markdown("### Select Candidates")

    # Sort logic
    combined = list(zip(results, resume_infos, range(len(results))))

    if sort_option == "Score (High-Low)":
        combined.sort(key=lambda x: x[0].get("score", 0), reverse=True)
    elif sort_option == "Score (Low-High)":
        combined.sort(key=lambda x: x[0].get("score", 0))
    elif sort_option == "Name (A-Z)":
        combined.sort(key=lambda x: x[1].get("name", "").lower())
    elif sort_option == "Name (Z-A)":
        combined.sort(key=lambda x: x[1].get("name", "").lower(), reverse=True)

    # Filter by score
    filtered = [item for item in combined if item[0].get("score", 0) >= min_score]

    # Display stats
    avg_score = sum(item[0].get("score", 0) for item in filtered) / len(filtered) if filtered else 0
    st.markdown(f"""
    <div style="background-color: #f0f2f6; padding: 10px; border-radius: 5px;">
        Showing <strong>{len(filtered)}</strong> of <strong>{len(combined)}</strong> candidates |
        Average score: <strong>{avg_score:.1f}/100</strong> |
        Selected: <strong>{len(st.session_state.selected_candidates)}</strong>
    </div>
    """, unsafe_allow_html=True)

    # Main candidate display
    for idx, (result, info, original_idx) in enumerate(filtered):
        score = result.get("score", 0)
        name = info.get("name", f"Candidate {idx + 1}")
        email = info.get("email", "")

        html_badge = generate_score_badge(score)
        card_class = "selected-candidate" if original_idx in st.session_state.selected_candidates else ""
        st.markdown(f'<div class="candidate-card {card_class}">', unsafe_allow_html=True)

        col1, col2 = st.columns([1, 20])

        with col1:
            is_selected = st.checkbox(
                "",
                key=f"select_{original_idx}",
                value=original_idx in st.session_state.selected_candidates,
                label_visibility="hidden"
            )
            if is_selected:
                st.session_state.selected_candidates.add(original_idx)
            else:
                st.session_state.selected_candidates.discard(original_idx)

        with col2:
            with st.expander(f"{name} - {score}/100", expanded=False):
                col_left, col_right = st.columns([1, 2])

                with col_left:
                    st.markdown(f"**Overall Match**")
                    st.markdown(f"<h4 style='margin-top: 0;'>{html_badge}</h4>", unsafe_allow_html=True)

                    if score >= 70:
                        st.success("Strong match for this position")
                    elif score >= 40:
                        st.warning("Moderate match for this position")
                    else:
                        st.error("Poor match for this position")

                    if email:
                        if st.button("📧 Send Email", key=f"email_{original_idx}"):
                            email_type = "Acceptance" if score >= 40 else "Rejection"
                            success, error = send_email_notification(
                                email_type,
                                email,
                                name,
                                score,
                                reason=result.get("reason", "")
                            )
                            if success:
                                st.success(f"Email sent to {email}")
                            else:
                                st.error(f"Failed to send email: {error}")

                    if st.button("📝 Generate Report and AI Question", key=f"report_{original_idx}"):
                        with st.spinner("Generating report..."):
                            cv_path = st.session_state.cv_uploaded[original_idx]
                            requirement_path = st.session_state.req_uploaded

                            response = requests.post(
                                "http://localhost:8000/api/generate_questions/",
                                data={"cv_path": cv_path, "requirement_path": requirement_path}
                            )

                            if response.status_code == 200:
                                st.session_state.generated_questions[original_idx] = response.json().get("questions", [])
                                st.success("Report generated successfully!")
                            else:
                                st.error("Failed to generate report")

                with col_right:
                    st.markdown("### Candidate Details")
                    st.markdown(f"**Email:** {email if email else 'Not available'}")
                    st.markdown(f"**Phone:** {info.get('phone', 'Not available')}")

                    if "skills" in info and info["skills"]:
                        st.markdown("**Top Skills:**")
                        st.write(", ".join(info["skills"][:5]))

                    st.markdown("**Evaluation Summary:**")
                    st.write(result.get('reason', 'No evaluation available'))

                    if original_idx in st.session_state.generated_questions:
                        st.markdown("---")
                        st.markdown("### Generated Interview Questions")
                        for i, question in enumerate(st.session_state.generated_questions[original_idx], 1):
                            st.markdown(f"""
                            <div class="question-box">
                                <strong>{i}. {question}</strong>
                            </div>
                            """, unsafe_allow_html=True)

                        pdf = FPDF()
                        pdf.set_auto_page_break(auto=True, margin=15)
                        pdf.add_page()
                        pdf.set_font("Arial", 'B', 16)
                        pdf.cell(0, 10, f"Evaluation Report for {name}", ln=True, align="C")
                        pdf.ln(10)

                        pdf.set_font("Arial", 'B', 12)
                        pdf.cell(0, 10, "Candidate Information", ln=True)
                        pdf.set_font("Arial", '', 10)
                        pdf.cell(0, 8, f"Name: {sanitize_text(name)}", ln=True)
                        pdf.cell(0, 8, f"Email: {sanitize_text(email)}", ln=True)
                        pdf.cell(0, 8, f"Phone: {sanitize_text(info.get('phone', 'Not available'))}", ln=True)
                        pdf.ln(5)

                        pdf.set_font("Arial", 'B', 12)
                        pdf.cell(0, 10, "Evaluation Summary", ln=True)
                        pdf.set_font("Arial", '', 10)
                        pdf.multi_cell(0, 8, f"Score: {score}/100")
                        pdf.multi_cell(0, 8, sanitize_text(result.get('reason', 'No evaluation available')))
                        pdf.ln(5)

                        if "skills" in info and info["skills"]:
                            pdf.set_font("Arial", 'B', 12)
                            pdf.cell(0, 10, "Top Skills:", ln=True)
                            pdf.set_font("Arial", '', 10)
                            pdf.multi_cell(0, 8, sanitize_text(", ".join(info["skills"][:5])))
                            pdf.ln(5)

                        if st.session_state.generated_questions.get(original_idx):
                            pdf.set_font("Arial", 'B', 12)
                            pdf.cell(0, 10, "Generated Interview Questions:", ln=True)
                            pdf.set_font("Arial", '', 10)
                            for i, question in enumerate(st.session_state.generated_questions[original_idx], 1):
                                pdf.multi_cell(0, 8, f"{i}. {sanitize_text(question)}")
                                pdf.ln(3)

                        pdf.ln(5)
                        pdf.set_font("Arial", 'I', 8)
                        pdf.cell(0, 10, f"Generated on {dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ln=True, align="C")

                        tmp_pdf = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                        pdf.output(tmp_pdf.name)
                        with open(tmp_pdf.name, "rb") as f:
                            st.download_button(
                                "📥 Download Full Report",
                                f.read(),
                                file_name=f"report_{name.replace(' ', '_')}.pdf",
                                mime="application/pdf",
                                key=f"download_report_{original_idx}"
                            )

                    # Interview scheduling section
                    st.markdown("---")
                    st.markdown("### Schedule Interview")

                    if st.checkbox(f"Schedule interview with {name}", key=f"schedule_{original_idx}"):
                        with st.form(key=f"interview_form_{original_idx}"):
                            # Initialize time in session state if not exists
                            if get_interview_key(original_idx) not in st.session_state:
                                st.session_state[get_interview_key(original_idx)] = dt.datetime.now().time().replace(microsecond=0)

                            interview_date = st.date_input(
                                "Date",
                                min_value=dt.datetime.now().date(),
                                key=f"date_{original_idx}"
                            )

                            interview_time = st.time_input(
                                "Time",
                                value=st.session_state[get_interview_key(original_idx)],
                                key=f"time_{original_idx}"
                            )

                            duration = st.selectbox(
                                "Duration (minutes)",
                                [30, 45, 60],
                                key=f"duration_{original_idx}"
                            )

                            submitted = st.form_submit_button("Confirm Interview")

                            if submitted:
                                # Update session state with the new time
                                st.session_state[get_interview_key(original_idx)] = interview_time

                                interview_dt = dt.datetime.combine(interview_date, interview_time)
                                if interview_dt <= dt.datetime.now():
                                    st.warning("Please select a future date/time")
                                else:
                                    try:
                                        meet_link, error_msg = create_google_meet_event(
                                            summary=f"Interview - {name}",
                                            description=f"""Interview with {name}
                                            Email: {email}
                                            Score: {score}/100
                                            Evaluation: {result.get('reason', '')}""",
                                            start_time=interview_dt.isoformat(),
                                            end_time=(interview_dt + dt.timedelta(minutes=duration)).isoformat(),
                                            time_zone='Asia/Kolkata',
                                            attendees_emails=[email] if email else []
                                        )

                                        if meet_link:
                                            st.success(f"Interview scheduled successfully!")
                                            st.info(f"Google Meet Link: {meet_link}")
                                        else:
                                            st.error(f"Failed to schedule interview: {error_msg}")

                                    except Exception as e:
                                        st.error(f"Scheduling failed: {str(e)}")

        st.markdown('</div>', unsafe_allow_html=True)

    # Batch actions section
    st.markdown("---")
    st.markdown("### Batch Actions for Selected Candidates")

    if st.session_state.selected_candidates:
        st.markdown(f"**{len(st.session_state.selected_candidates)} candidates selected**")

        action_col1, action_col2, action_col3 = st.columns(3)

        with action_col1:
            if st.button("📧 Email Selected (Acceptance)"):
                sent = 0
                for idx in st.session_state.selected_candidates:
                    result = results[idx]
                    info = resume_infos[idx]
                    if info.get("email") and result.get("score", 0) >= 40:
                        success, error = send_email_notification(
                            "Acceptance",
                            info["email"],
                            info.get("name", f"Candidate {idx+1}"),
                            result.get("score", 0)
                        )
                        if success:
                            sent += 1
                st.success(f"Sent acceptance emails to {sent} selected candidates")

        with action_col2:
            if st.button("📧 Email Selected (Rejection)"):
                sent = 0
                for idx in st.session_state.selected_candidates:
                    result = results[idx]
                    info = resume_infos[idx]
                    if info.get("email") and result.get("score", 0) < 40:
                        success, error = send_email_notification(
                            "Rejection",
                            info["email"],
                            info.get("name", f"Candidate {idx+1}"),
                            result.get("score", 0),
                            reason=result.get("reason", "")
                        )
                        if success:
                            sent += 1
                st.success(f"Sent rejection emails to {sent} selected candidates")

        with action_col3:
            if st.button("📄 Generate Questions PDF"):
                pdf = FPDF()
                pdf.set_auto_page_break(auto=True, margin=15)
                pdf.add_page()
                pdf.set_font("Arial", 'B', 16)
                pdf.cell(0, 10, "AI-Generated Interview Questions", ln=True, align="C")
                pdf.ln(10)

                for idx in st.session_state.selected_candidates:
                    info = resume_infos[idx]
                    name = info.get("name", f"Candidate {idx + 1}")
                    cv_path = st.session_state.cv_uploaded[idx]
                    requirement_path = st.session_state.req_uploaded

                    response = requests.post(
                        "http://localhost:8000/api/generate_questions/",
                        data={"cv_path": cv_path, "requirement_path": requirement_path}
                    )

                    if response.status_code == 200:
                        questions = response.json().get("questions", [])
                        pdf.set_font("Arial", 'B', 12)
                        pdf.multi_cell(0, 10, f"Candidate: {sanitize_text(name)}")
                        pdf.ln(5)
                        pdf.set_font("Arial", '', 10)
                        for i, question in enumerate(questions, 1):
                            pdf.multi_cell(0, 8, f"{i}. {sanitize_text(question)}")
                            pdf.ln(3)
                        pdf.ln(5)

                pdf.set_font("Arial", 'I', 8)
                pdf.cell(0, 10, f"Generated on {dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ln=True, align="C")

                tmp_pdf = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                pdf.output(tmp_pdf.name)
                with open(tmp_pdf.name, "rb") as f:
                    st.download_button(
                        "📥 Download Questions PDF",
                        f.read(),
                        file_name="interview_questions.pdf",
                        mime="application/pdf",
                        key="download_questions_pdf"
                    )
    else:
        st.warning("No candidates selected. Use checkboxes to select candidates for batch actions.")

    # Global actions
    st.markdown("---")
    st.markdown("### Session Management")

    reset_col1, reset_col2, reset_col3 = st.columns(3)

    with reset_col1:
        if st.button("🔄 Process New Resumes"):
            st.session_state.cv_uploaded = []
            st.session_state.resume_infos = []
            st.session_state.results = []
            st.session_state.selected_candidates = set()
            st.session_state.step = 1
            st.rerun()

    with reset_col3:
        if st.button("🚀 Start New Session"):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.session_state.step = 1
            st.rerun()