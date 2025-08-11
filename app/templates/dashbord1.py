import os
import streamlit as st
import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure page settings
st.set_page_config(
    page_title="RecruitFlow",
    layout="wide",
    initial_sidebar_state="expanded"
)
st.title("RecruitFlow 🚀")

# Custom CSS for clean interface
st.markdown("""
<style>
    .candidate-card {
        padding: 15px;
        margin-bottom: 8px;
        background-color: white;
    }
    .improvement-section {
        background-color: #f8f9fa;
        padding: 10px;
        border-radius: 5px;
        margin-top: 10px;
    }
</style>
""", unsafe_allow_html=True)

# Initialize session state
if "step" not in st.session_state:
    st.session_state.step = 1
    st.session_state.cv_uploaded = []
    st.session_state.req_uploaded = None
    st.session_state.resume_infos = []
    st.session_state.improvements = []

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
                        else:
                            st.warning(f"Failed to extract info from {cv_file.name}")

                    else:
                        st.warning(f"Failed to upload {cv_file.name}")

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

    if req_file and st.button("Generate Improvements", key="generate_improvements"):
        with st.spinner("Processing job requirements..."):
            try:
                response = requests.post(
                    "http://localhost:8000/api/upload/",
                    files={"file": (req_file.name, req_file, req_file.type)}
                )

                if response.status_code == 200:
                    st.session_state.req_uploaded = response.json()["stored_path"]
                    st.session_state.improvements = []

                    progress_bar = st.progress(0)
                    total_resumes = len(st.session_state.cv_uploaded)

                    for i, cv_path in enumerate(st.session_state.cv_uploaded):
                        try:
                            improve_res = requests.post(
                                "http://localhost:8000/api/generate_resume_improvements/",
                                data={
                                    "cv_path": cv_path,
                                    "requirement_path": st.session_state.req_uploaded,
                                },
                            )

                            if improve_res.status_code == 200:
                                st.session_state.improvements.append(improve_res.json().get("improvements", {}))
                            else:
                                st.session_state.improvements.append({})
                                st.warning(f"Failed to generate improvements for resume {i+1}")

                        except Exception as e:
                            st.error(f"Error processing resume {i+1}: {str(e)}")
                            st.session_state.improvements.append({})

                        progress_bar.progress((i + 1) / total_resumes)

                    progress_bar.empty()

                    if st.session_state.improvements:
                        st.session_state.step = 3
                        st.rerun()
                    else:
                        st.error("No improvements generated successfully.")
                else:
                    st.error("Failed to upload job requirements.")
            except Exception as e:
                st.error(f"Error processing requirements: {str(e)}")

# Step 3: Display Improvements
elif st.session_state.step == 3:
    st.header("📝 Resume Improvement Suggestions")
    resume_infos = st.session_state.get("resume_infos", [])
    improvements = st.session_state.get("improvements", [])

    if not resume_infos or not improvements:
        st.error("No data available. Please go back and process resumes and requirements.")
        if st.button("Go Back to Step 1"):
            st.session_state.step = 1
            st.rerun()
    else:
        # Display candidates and their improvements
        for idx, (info, improvement) in enumerate(zip(resume_infos, improvements)):
            name = info.get("name", f"Candidate {idx + 1}")
            email = info.get("email", "")

            st.markdown(f'<div class="candidate-card">', unsafe_allow_html=True)

            with st.expander(f"{name}", expanded=False):
                col_left, col_right = st.columns([0.1, 2])
                with col_right:
                    st.markdown("### Improvement Suggestions")
                    if improvement:
                        with st.container():
                            st.markdown('<div class="improvement-section">', unsafe_allow_html=True)
                            for section, suggestions in improvement.items():
                                st.markdown(f"**{section}:**")
                                for suggestion in suggestions:
                                    st.markdown(f"- {suggestion}")
                            st.markdown('</div>', unsafe_allow_html=True)
                    else:
                        st.info("No improvement suggestions available for this candidate.")

            st.markdown('</div>', unsafe_allow_html=True)

        # Global actions
        st.markdown("---")
        st.markdown("### Session Management")

        reset_col1, reset_col2, reset_col3 = st.columns(3)

        with reset_col1:
            if st.button("🔄 Process New Resumes"):
                st.session_state.cv_uploaded = []
                st.session_state.resume_infos = []
                st.session_state.improvements = []
                st.session_state.step = 1
                st.rerun()

        with reset_col3:
            if st.button("🚀 Start New Session"):
                for key in list(st.session_state.keys()):
                    del st.session_state[key]
                st.session_state.step = 1
                st.rerun()