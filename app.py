# ======================================================
# 🏗 Mumbai Construction Compliance Assistant
# ======================================================

import os
import io
import copy
import json
import time
import tempfile
import pandas as pd
import streamlit as st
import plotly.express as px
import speech_recognition as sr

from datetime import date
from datetime import datetime
from langdetect import detect
from pydub import AudioSegment
from datetime import timedelta, date
from typing import Dict, Any, List
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from google.oauth2 import service_account
from googleapiclient.discovery import build
from streamlit_mic_recorder import mic_recorder
from langchain_community.document_loaders import PyPDFLoader
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Flowable

from mumbai import (
    build_or_load_vectorstore,
    load_projects,
    save_projects,
    create_project,
    update_project,
    generate_compliance_items,
    generate_llm_text,
    MAX_TOKENS,
    EMAIL_USER,
    EMAIL_PASSWORD,
    NOTIFY_EMAIL_TO,
)

# ======================================================
# Streamlit Config
# ======================================================

st.set_page_config(
    page_title="Mumbai Construction Compliance Assistant",
    page_icon="🏗",
    layout="wide",
)

# ======================================================
# Custom Dark Theme + Layout CSS
# ======================================================

CUSTOM_CSS = """
<style>
    .block-container {
        background-color: #11121A !important;
        color: #ffffff !important;
        padding-top: 2rem;
    }
    
    section[data-testid="stSidebar"] {
        background-color: #1a1b24 !important;
        border-right: 1px solid #444;
    }

    input, textarea, select {
        background-color: #1e1f28 !important;
        color: #ffffff !important;
        border: 1px solid #555 !important;
        border-radius: 6px !important;
    }

    button {
        border-radius: 6px !important;
    }

    h1, h2, h3, h4, h5, label, .st-markdown {
        color: #ffffff !important;
    }

    .top-nav {
        background: #1f2933;
        padding: 0.5rem 1.5rem;
        border-radius: 12px;
        margin-bottom: 1.5rem;
        border: 1px solid #2d3748;
    }

    .top-nav-title {
        font-size: 1.1rem;
        font-weight: 600;
        display: flex;
        align-items: center;
        gap: 0.4rem;
    }

    .menu-item-active {
        background: #2563eb;
        color: white !important;
        border-radius: 10px;
        padding: 6px 14px;
        border: 1px solid #1d4ed8;
        font-weight: 600;
        text-align: center;
    }

    .menu-item-inactive {
        background: #1e1f28;
        color: #e5e7eb !important;
        border-radius: 10px;
        padding: 6px 14px;
        border: 1px solid #4b5563;
        text-align: center;
    }

    .metric-card {
        background: #151622;
        border-radius: 12px;
        padding: 1rem;
        border: 1px solid #2d3748;
        text-align: left;
    }

    .section-card {
        background: #151622;
        border-radius: 12px;
        padding: 1rem;
        border: 1px solid #2d3748;
        margin-bottom: 1rem;
    }

    .legal-chip {
        background-color: #111827;
        border-radius: 999px;
        padding: 0.2rem 0.6rem;
        font-size: 0.75rem;
        border: 1px solid #4b5563;
        margin-right: 0.3rem;
        display: inline-block;
        margin-top: 0.25rem;
    }

    .badge {
        display: inline-block;
        padding: 0.15rem 0.5rem;
        border-radius: 999px;
        font-size: 0.75rem;
        margin-right: 0.3rem;
        background-color: #1f2933;
        border: 1px solid #4b5563;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

st.markdown("""
<script>
document.addEventListener("DOMContentLoaded", function() {
    var hideAlerts = function() {
        var elements = parent.document.querySelectorAll('.stAlert');
        elements.forEach(el => el.style.display = 'none');
    };
    hideAlerts(); 
    setInterval(hideAlerts, 1000);
});
</script>
""", unsafe_allow_html=True)

# ======================================================
# Helper functions for projects / dates / persistence
# ======================================================

def _parse_project_dates(projects: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert ISO date strings back to datetime.date objects for UI usage.
    """
    for proj in projects.values():
        items = proj.get("items", [])
        for item in items:
            for fld in ("start_date", "end_date"):
                v = item.get(fld)
                if isinstance(v, str) and v:
                    try:
                        item[fld] = date.fromisoformat(v)
                    except ValueError:
                        item[fld] = None
    return projects


def _serialize_project_dates(projects: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deep-copy projects and convert datetime.date into ISO strings
    so JSON persistence in mumbai.save_projects keeps working.
    """
    projects_copy = copy.deepcopy(projects)
    for proj in projects_copy.values():
        items = proj.get("items", [])
        for item in items:
            for fld in ("start_date", "end_date"):
                v = item.get(fld)
                if isinstance(v, date):
                    item[fld] = v.isoformat()
    return projects_copy


def safe_save_projects(projects: Dict[str, Any]) -> None:
    serializable = _serialize_project_dates(projects)
    save_projects(serializable)

def generate_checklist_pdf(project: Dict[str, Any]) -> bytes:
    

    # Footer + Page number (NO BORDER)
    class FooterPage(Flowable):
        def draw(self):
            canvas = self.canv
            width, height = A4
            canvas.setFont("Helvetica", 8)
            today = date.today().strftime("%d-%m-%Y")
            page = canvas.getPageNumber()
            canvas.drawString(25, 25, f"Generated on: {today} · Confidential")
            canvas.drawRightString(width - 25, 25, f"Page {page}")

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        rightMargin=40, leftMargin=40,
        topMargin=40, bottomMargin=60
    )

    styles = getSampleStyleSheet()
    title = ParagraphStyle('title', parent=styles['Heading1'], fontSize=18, leading=22)
    heading = ParagraphStyle('heading', parent=styles['Heading3'], leading=16)
    normal = ParagraphStyle('normal', parent=styles['BodyText'], fontSize=11, leading=16)

    story = []

    # FIRST PAGE FOOTER TAG
    story.append(FooterPage())
    story.append(Paragraph(f"🏗 <b>{project.get('name','')}</b>", title))
    story.append(Paragraph(project.get("description",""), normal))
    story.append(Spacer(1, 12))

    story.append(Paragraph("📋 <b>Checklist Items</b>", heading))
    story.append(Spacer(1, 10))

    items = project.get("items", [])
    today = date.today()

    completed = []
    in_progress = []
    pending = []
    overdue = []

    # Phase groups
    PHASE_LABEL = {
        "pre_construction": "Pre-Construction",
        "during_construction": "During Construction",
        "post_construction": "Post-Construction",
    }
    phase_groups = {"pre_construction": [], "during_construction": [], "post_construction": []}

    for it in items:
        phase = it.get("phase", "pre_construction").replace(" ", "_").lower()
        phase_groups.get(phase, phase_groups["pre_construction"]).append(it)

    count = 1

    # Render all phases
    for phase_key in ["pre_construction", "during_construction", "post_construction"]:
        section_items = phase_groups.get(phase_key, [])
        if not section_items:
            continue

        story.append(Paragraph(f"<b>——— {PHASE_LABEL[phase_key]} ———</b>", normal))
        story.append(Spacer(1, 8))

        for it in section_items:
            status = it.get("status", "Not Completed")
            start = it.get("start_date", "—")
            end = it.get("end_date", "—")
            text = f"{count}. <b>{it['title']}</b><br/>"
            text += f"&nbsp;&nbsp;&nbsp;&nbsp;Status: {status} | Start: {start} | End: {end}"

            overdue_flag = False
            try:
                if isinstance(end, str) and end not in ("","—"):
                    if date.fromisoformat(end) < today and status != "Completed":
                        overdue_flag = True
            except:
                pass

            if overdue_flag:
                text += " ⚠"
                overdue.append(it)

            if status == "Completed": completed.append(it)
            elif status == "In Progress": in_progress.append(it)
            else: pending.append(it)

            story.append(Paragraph(text, normal))
            story.append(Spacer(1, 6))
            count += 1

        story.append(Spacer(1, 12))

    # Summary starts right after last phase (new page)
    story.append(PageBreak())
    story.append(FooterPage())

    C, P, N, O = len(completed), len(in_progress), len(pending), len(overdue)

    story.append(Paragraph("📊 <b>Summary</b>", heading))
    story.append(Spacer(1, 10))

    story.append(Paragraph(
        f"✔ Completed: {C} &nbsp;&nbsp;&nbsp;&nbsp;"
        f"⏳ In Progress: {P} &nbsp;&nbsp;&nbsp;&nbsp;"
        f"❌ Not Completed: {N} &nbsp;&nbsp;&nbsp;&nbsp;"
        f"⚠ Overdue: {O}", normal
    ))
    story.append(Spacer(1, 14))

    if C:
        story.append(Paragraph("✔ All completed tasks are fully compliant.", normal))
        story.append(Spacer(1, 10))

    if P:
        story.append(Paragraph("<b>⏳ In Progress – Estimated Timelines</b>", heading))
        num = 1
        for it in in_progress:
            story.append(Paragraph(f"{num}. {it['title']} — 2-4 weeks", normal))
            story.append(Spacer(1, 4))
            num += 1
        story.append(Spacer(1, 12))

    if N:
        story.append(Paragraph("<b>❌ Pending – Required Next Actions</b>", heading))
        num = 1
        for it in pending:
            story.append(Paragraph(f"{num}. {it['title']} — complete required documents and approvals.", normal))
            story.append(Spacer(1, 4))
            num += 1

    doc.build(story)
    return buffer.getvalue()

def upload_to_google_drive(file_bytes: bytes, filename: str, mime_type: str) -> str | None:
    """
    Upload a file to Google Drive using a service account.
    Shows success message for 3 seconds.
    """

    FOLDER_ID = st.secrets["GOOGLE_DRIVE_FOLDER_ID"] 

    try:
        from googleapiclient.http import MediaIoBaseUpload
    except ImportError:
        st.warning("Install Google API packages first!")
        return None

    creds_info = st.secrets["gcp_service_account"]  
    if isinstance(creds_info, str):
        creds_info = json.loads(creds_info)

    scopes = ["https://www.googleapis.com/auth/drive.file"]
    creds = service_account.Credentials.from_service_account_info(creds_info, scopes=scopes)
    service = build("drive", "v3", credentials=creds)

    media = MediaIoBaseUpload(io.BytesIO(file_bytes), mimetype=mime_type)
    file_metadata = {"name": filename, "parents": [FOLDER_ID]}
    created = service.files().create(
        body=file_metadata, media_body=media, fields="id, webViewLink"
    ).execute()

    success = st.success("Google Drive connect successfully! 🎉")
    time.sleep(3)
    success.empty()

    return created.get("webViewLink")

# ======================================================
# MAIL NOTIFICATIONS - SINGLE EMAIL WITH PDF SUMMARY
# ======================================================

from mumbai import EMAIL_USER, EMAIL_PASSWORD, NOTIFY_EMAIL_TO


def send_email_notification(
    overdue_items: List[Dict[str, Any]],
    project: Dict[str, Any],
    pdf_bytes: bytes | None = None,
) -> bool:
    try:import yagmail
    except ImportError:
        return False

    if not EMAIL_USER or not EMAIL_PASSWORD or not NOTIFY_EMAIL_TO:
        return False

    project_name = project.get("name", "Project")
    total = len(overdue_items)

    subject = f"Urgent Compliance Alert | {project_name} | {datetime.now().strftime('%Y%m%d-%H%M%S')}"

    rows_html = ""
    for idx, item in enumerate(overdue_items, start=1):
        rows_html += f"""
        <tr>
            <td style="padding:4px 8px; border:1px solid #ddd; text-align:center;">{idx}</td>
            <td style="padding:4px 8px; border:1px solid #ddd;">{item.get('title','')}</td>
            <td style="padding:4px 8px; border:1px solid #ddd; text-align:center;">{item.get('status','')}</td>
            <td style="padding:4px 8px; border:1px solid #ddd; text-align:center;">{item.get('end_date','')}</td>
        </tr>
        """

    body_html = f"""
<div style="font-family:Arial, sans-serif; font-size:13px; color:#111;">

  <div style="padding:10px 14px; border-bottom:3px solid #2563eb; background:#0f172a; color:#f9fafb;">
    <div style="font-size:16px; font-weight:bold; letter-spacing:0.3px;">
      Mumbai Construction Compliance Assistant
    </div>
    <div style="font-size:11px; color:#cbd5e1;">
      DCPR 2034 · NBC 2016 · Fire Act · BMC Circulars · MoEF
    </div>
  </div>

  <div style="padding:18px 14px;">
    <p>Dear Team,</p>

    <p>
      The following <strong>{total}</strong> compliance item(s) are currently
      <strong>overdue</strong> in:
    </p>

    <p style="margin:0 0 10px 0;">
      <strong>Project:</strong> {project_name}
    </p>

    <table style="border-collapse:collapse; width:100%; margin:12px 0;">
      <thead>
        <tr style="background:#f3f4f6;">
          <th style="padding:6px 8px; border:1px solid #ddd; text-align:center; width:40px;">#</th>
          <th style="padding:6px 8px; border:1px solid #ddd; text-align:left;">Task</th>
          <th style="padding:6px 8px; border:1px solid #ddd; text-align:center; width:90px;">Status</th>
          <th style="padding:6px 8px; border:1px solid #ddd; text-align:center; width:100px;">Due Date</th>
        </tr>
      </thead>
      <tbody>
        {rows_html}
      </tbody>
    </table>

    <p><strong>Recommended next actions:</strong></p>
    <ul style="margin:4px 0 12px 18px;">
      <li>Review the overdue items in the attached Checklist PDF.</li>
      <li>Assign responsibility and updated deadlines for each task.</li>
      <li>Update the compliance system status after action taken.</li>
      <li>Escalate critical statutory dependencies to lead engineer.</li>
    </ul>

    <p style="margin-top:12px;">
      Regards,<br>
      <strong>Compliance Automation System</strong>
    </p>
  </div>
</div>
"""

    cc_emails: list[str] = [
        # "cc1@example.com",
    ]

    attachments = None
    tmp_path = None
    if pdf_bytes:
     tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
     tmp.write(pdf_bytes)
     tmp.flush()
     tmp.close()
     tmp_path = tmp.name
     attachments = [tmp_path]


    try:
        yag = yagmail.SMTP(EMAIL_USER, EMAIL_PASSWORD)
        yag.send(
            to=NOTIFY_EMAIL_TO,
            cc=cc_emails or None,
            subject=subject,
            contents=[body_html],
            attachments=attachments,
        )
        return True
    except Exception:
        return False


def find_overdue_items(project: Dict[str, Any]) -> List[Dict[str, Any]]:
    today = date.today()
    overdue_list: List[Dict[str, Any]] = []

    for item in project.get("items", []):
        end_date = item.get("end_date")
        if isinstance(end_date, str) and end_date:
            try:
                end_date = date.fromisoformat(end_date)
            except Exception:
                end_date = None
        if isinstance(end_date, date) and end_date < today and item.get("status") != "Completed":
            overdue_list.append(item)

    return overdue_list


def trigger_notifications_for_project(
    project: Dict[str, Any],
    pdf_bytes: bytes | None = None,
) -> None:

    overdue_items = find_overdue_items(project)
    msg = st.empty()

    if not overdue_items:
        with msg.container():
            st.success("No overdue items")
            time.sleep(2)
        msg.empty()
        return

    ok = send_email_notification(overdue_items, project, pdf_bytes)

    with msg.container():
        if ok:
            st.success(f"Email sent with {len(overdue_items)} overdue item(s) summary")
        else:
            st.error("Email sending failed")
        time.sleep(3)
    msg.empty()

# ======================================================
# Cached Data Loading
# ======================================================

@st.cache_resource
def get_vectorstore():
    return build_or_load_vectorstore()


@st.cache_resource
def get_initial_projects():
    projects = load_projects()
    return _parse_project_dates(projects)


# ======================================================
# Session State Init
# ======================================================

if "projects" not in st.session_state:
    st.session_state.projects = get_initial_projects()

if "selected_project_id" not in st.session_state:
    st.session_state.selected_project_id = None

if "active_page" not in st.session_state:
    st.session_state.active_page = "Dashboard"  # Dashboard, Checklist, New, Chatbot

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

with st.spinner("Loading compliance knowledge base..."):
    vectordb = get_vectorstore()

os.makedirs("pdfs", exist_ok=True)
os.makedirs("project_images", exist_ok=True)

# ======================================================
# Sidebar – Projects + Uploads (with Google Drive)
# ======================================================

with st.sidebar:
    st.title("📁 Saved Mumbai Projects")

    pid_to_delete = None

    if st.session_state.projects:
        for pid, proj in st.session_state.projects.items():
            with st.container():
                c1, c2 = st.columns([4, 1])
                with c1:
                    if st.button(f"📁 {proj['name']}", key=f"btn_{pid}", use_container_width=True):
                        st.session_state.selected_project_id = pid
                        st.session_state.active_page = "Checklist"
                with c2:
                    if st.button("🗑", key=f"del_{pid}", use_container_width=True):
                        pid_to_delete = pid
    else:
        st.info("No projects yet. Use New Project tab.")

    if pid_to_delete is not None:
        if pid_to_delete in st.session_state.projects:
            del st.session_state.projects[pid_to_delete]
            safe_save_projects(st.session_state.projects)
            if st.session_state.get("selected_project_id") == pid_to_delete:
                st.session_state.selected_project_id = None
            st.success("🗑 Project deleted successfully.")

    st.markdown("---")

    max_projects = 20
    current_count = len(st.session_state.projects)

    if st.button("➕ New Project", use_container_width=True):
        if current_count >= max_projects:
            st.warning("You have reached the limit of 20 projects. Delete a project to create a new one.")
        else:
            st.session_state.selected_project_id = None
            st.session_state.active_page = "New"

    st.markdown("---")

    if "show_upload_panel" not in st.session_state:
        st.session_state.show_upload_panel = False
    if "has_pending_uploads" not in st.session_state:
        st.session_state.has_pending_uploads = False

    st.markdown("### 📎 Upload Project Updates")

    st.markdown(
        """
        <style>
        .upload-icon-wrapper {
            display: flex;
            align-items: center;
            gap: 4px;
            margin-bottom: 4px;
        }
        .upload-icon-btn button {
            border-radius: 999px !important;
            border: 1px solid #4b5563 !important;
            padding: 0.35rem 0.7rem !important;
            background: radial-gradient(circle at top left, #1e293b, #020617) !important;
        }
        .upload-icon-btn button:hover {
            transform: translateY(-1px) scale(1.05);
            box-shadow: 0 0 10px rgba(96,165,250,0.9);
            border-color: #60a5fa !important;
        }
        .upload-badge {
            width: 10px;
            height: 10px;
            border-radius: 999px;
            background-color: #ef4444;
            box-shadow: 0 0 8px rgba(239,68,68,0.9);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.container():
        st.markdown('<div class="upload-icon-wrapper">', unsafe_allow_html=True)
        col_icon, col_badge, _ = st.columns([1, 0.3, 4])

        with col_icon:
            st.markdown('<div class="upload-icon-btn">', unsafe_allow_html=True)
            if st.button("📎", key="upload_toggle", help="Upload project files"):
                st.session_state.show_upload_panel = not st.session_state.show_upload_panel
            st.markdown("</div>", unsafe_allow_html=True)

        with col_badge:
            if st.session_state.has_pending_uploads:
                st.markdown('<div class="upload-badge"></div>', unsafe_allow_html=True)

        st.markdown("</div>", unsafe_allow_html=True)

    summary_context_parts = []
    summary_files_info = []

    if st.session_state.show_upload_panel:

        uploads = st.file_uploader(
            "",
            type=["pdf", "png", "jpg", "jpeg", "mp4", "mov", "avi", "mkv", "doc", "docx"],
            accept_multiple_files=True,
            key="sidebar_uploads",
        )

        st.session_state.has_pending_uploads = bool(uploads)

        # fade-out success message helper
        def fade_success(msg):
            st.success(msg)
            st.markdown(
                """
                <script>
                setTimeout(function(){
                    var elements = parent.document.querySelectorAll('.stAlert');
                    elements.forEach(el => el.style.display = 'none');
                }, 3000);
                </script>
                """,
                unsafe_allow_html=True,
            )

        if uploads:
            for file in uploads:
                filename = file.name
                file_bytes_buffer = file.getbuffer()
                raw_bytes = bytes(file_bytes_buffer)
                lower_name = filename.lower()

                # PDFs
                if lower_name.endswith(".pdf"):
                    pdf_path = os.path.join("pdfs", filename)
                    with open(pdf_path, "wb") as f:
                        f.write(file_bytes_buffer)

                    try:
                        loader = PyPDFLoader(pdf_path)
                        docs = loader.load()
                        if docs:
                            vectordb.add_documents(docs)
                            try:
                                vectordb.persist()
                            except Exception:
                                pass
                            snippet = "\n\n".join(d.page_content[:600] for d in docs[:2])
                            summary_context_parts.append(f"PDF '{filename}' content snippet:\n{snippet}")
                    except Exception as e:
                        st.warning(f"⚠ Error processing PDF {filename}: {e}")

                    st.success(f"📘 Added PDF: {filename}")
                    st.markdown(
                    """
                   <script>
                   setTimeout(function(){
                   var elements = parent.document.querySelectorAll('.stAlert');
                   elements.forEach(el => el.style.display = 'none');
                   }, 3000);
                   </script>
                    """,
                   unsafe_allow_html=True,
                    )


                    drive_link = upload_to_google_drive(raw_bytes, filename, "application/pdf")
                    if drive_link:
                        st.caption(f"☁ Uploaded to Google Drive: {drive_link}")

                    summary_files_info.append(f"PDF file: {filename}")

                # Images
                elif any(lower_name.endswith(ext) for ext in [".png", ".jpg", ".jpeg"]):
                    img_dir = "project_images"
                    os.makedirs(img_dir, exist_ok=True)
                    img_path = os.path.join(img_dir, filename)
                    with open(img_path, "wb") as f:
                        f.write(file_bytes_buffer)

                    fade_success(f"🖼 Saved image: {filename}")

                    drive_link = upload_to_google_drive(raw_bytes, filename, "image/jpeg")
                    if drive_link:
                        st.caption(f"☁ Uploaded to Google Drive: {drive_link}")

                    summary_files_info.append(f"Image file: {filename}")

                # Videos & Others
                else:
                    other_dir = "project_files"
                    os.makedirs(other_dir, exist_ok=True)
                    other_path = os.path.join(other_dir, filename)

                    if lower_name.endswith((".mp4", ".mov", ".avi", ".mkv")):
                        total_size = len(file_bytes_buffer)
                        chunk_size = 1024 * 1024
                        progress = st.progress(0, text=f"Uploading {filename}...")

                        written = 0
                        with open(other_path, "wb") as f:
                            for i in range(0, total_size, chunk_size):
                                chunk = file_bytes_buffer[i:i + chunk_size]
                                f.write(chunk)
                                written += len(chunk)
                                progress.progress(min(written / total_size, 1.0))

                        progress.empty()
                        fade_success(f"🎬 Video saved: {filename}")

                    else:
                        with open(other_path, "wb") as f:
                            f.write(file_bytes_buffer)
                        fade_success(f"📁 Saved file: {filename}")

                    if lower_name.endswith(".doc"):
                        mime_type = "application/msword"
                    elif lower_name.endswith(".docx"):
                        mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    elif lower_name.endswith(".mp4"):
                        mime_type = "video/mp4"
                    elif lower_name.endswith(".mov"):
                        mime_type = "video/quicktime"
                    elif lower_name.endswith(".avi"):
                        mime_type = "video/x-msvideo"
                    elif lower_name.endswith(".mkv"):
                        mime_type = "video/x-matroska"
                    else:
                        mime_type = "application/octet-stream"

                    drive_link = upload_to_google_drive(raw_bytes, filename, mime_type)
                    if drive_link:
                        st.caption(f"☁ Uploaded to Google Drive: {drive_link}")

                    summary_files_info.append(f"Other file: {filename}")

        if summary_files_info:
            st.markdown("### 📊 Project Progress Summary (Auto-Generated)")

            try:
                files_list_text = "\n".join(f"- {info}" for info in summary_files_info)
                context_snippets = (
                    "\n\n".join(summary_context_parts)
                    if summary_context_parts
                    else "No readable text content available (images / videos / generic files)."
                )

                prompt = (
                    "You are a Mumbai construction project progress assistant.\n"
                    "The user has just uploaded the following project update files:\n"
                    f"{files_list_text}\n\n"
                    "Some text snippets from PDFs (if any):\n"
                    f"{context_snippets}\n\n"
                    "Using only this information and typical construction workflows, generate a short, structured summary:\n"
                    "1) Which parts of the project seem likely to be COMPLETED.\n"
                    "2) Which parts are IN PROGRESS or should be NEXT.\n"
                    "3) A clear step-by-step PROCESS to move forward (mention key approvals, documents or inspections).\n"
                    "4) Rough TIME ESTIMATES (in weeks/months) for each major upcoming step.\n\n"
                    "Keep the tone practical and concise, using bullet points."
                )

                summary_text = generate_llm_text(
                    system_prompt="You are an experienced Mumbai construction project manager and compliance expert.",
                    user_prompt=prompt,
                    max_tokens=MAX_TOKENS,
                )

                st.markdown(
                    """
                    <div style="
                        background-color:#151622;
                        border:1px solid #2d3748;
                        border-radius:12px;
                        padding:12px 14px;
                        margin-top:8px;
                        font-size:0.9rem;
                    ">
                        <div style="font-weight:600;margin-bottom:6px;">
                            📌 Auto-Analysis of Latest Project Updates
                        </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.markdown(summary_text)
                st.markdown("</div>", unsafe_allow_html=True)

            except Exception as e:
                st.warning(f"⚠ Could not generate progress summary from uploads: {e}")

# ======================================================
# Center Header + Top Navigation
# ======================================================

with st.container():
    st.markdown(
        """
        <style>
            .center-header {
                width: 100%;
                text-align: center;
                padding: 10px 0;
                margin-bottom: 1rem;
            }
            .center-header-title {
                font-size: 1.6rem;
                font-weight: 700;
                color: #ffffff !important;
            }
            .center-header-sub {
                font-size: 0.85rem;
                color: #cbd5e1 !important;
            }
        </style>

        <div class="center-header">
            <div class="center-header-title">🏗 Mumbai Construction Compliance Assistant</div>
            <div class="center-header-sub">DCPR 2034 · NBC 2016 · Fire Act · BMC Circulars · MoEF</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

menu_cols = st.columns(4)
labels = [("Chatbot", "🤖"), ("New", "✨"), ("Checklist", "📋"), ("Dashboard", "📊")]
for (label, icon), col in zip(labels, menu_cols):
    with col:
        active = (st.session_state.active_page == label)
        css_class = "menu-item-active" if active else "menu-item-inactive"
        if st.button(f"{icon} {label}", key=f"menu_{label}", use_container_width=True):
            st.session_state.active_page = label


# ======================================================
# Helper Functions
# ======================================================

def compute_project_stats(projects: Dict[str, Any]):
    total_projects = len(projects)
    total_items = 0
    completed_items = 0
    in_progress_items = 0
    pending_items = 0
    overdue_items = 0
    today = date.today()

    for proj in projects.values():
        items = proj.get("items", [])
        total_items += len(items)
        for i in items:
            status = i.get("status")
            if status == "Completed":
                completed_items += 1
            elif status == "In Progress":
                in_progress_items += 1
            else:
                pending_items += 1

            end_d = i.get("end_date")
            if isinstance(end_d, str) and end_d:
                try:
                    end_d = date.fromisoformat(end_d)
                except ValueError:
                    end_d = None
            if isinstance(end_d, date) and end_d < today and status != "Completed":
                overdue_items += 1

    completion_rate = (completed_items / total_items * 100) if total_items else 0
    return {
        "total_projects": total_projects,
        "total_items": total_items,
        "completed": completed_items,
        "in_progress": in_progress_items,
        "pending": pending_items,
        "overdue": overdue_items,
        "completion_rate": round(completion_rate, 1),
    }


def show_status_overview(items: List[Dict[str, Any]]):
    completed = [i for i in items if i.get("status") == "Completed"]
    in_progress = [i for i in items if i.get("status") == "In Progress"]
    pending = [i for i in items if i.get("status") in (None, "Not Completed")]

    today = date.today()
    overdue = []
    for i in items:
        end_d = i.get("end_date")
        if isinstance(end_d, str) and end_d:
            try:
                end_d = date.fromisoformat(end_d)
            except ValueError:
                end_d = None
        if isinstance(end_d, date) and end_d < today and i.get("status") != "Completed":
            overdue.append(i)

    st.markdown("### 📊 Status Overview")

    progress = len(completed) / len(items) if items else 0
    st.progress(progress)
    st.caption(f"Overall Checklist Completion: *{int(progress * 100)}%*")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(f"<span class='badge'>✓ Completed: {len(completed)}</span>", unsafe_allow_html=True)
    with col2:
        st.markdown(f"<span class='badge'>⏳ In Progress: {len(in_progress)}</span>", unsafe_allow_html=True)
    with col3:
        st.markdown(f"<span class='badge'>❌ Not Started: {len(pending)}</span>", unsafe_allow_html=True)
    with col4:
        st.markdown(f"<span class='badge'>⚠ Overdue: {len(overdue)}</span>", unsafe_allow_html=True)


def normalize_date_field(value):
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    if isinstance(value, date):
        return value
    return None


# ======================================================
# PAGE: CHATBOT – Voice + Auto Language + Same-Language Reply
# ======================================================

if st.session_state.active_page == "Chatbot":

    st.markdown("## 🤖 Compliance Chat Assistant")
    st.caption("Speak or type your question about Mumbai construction rules.")

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "show_uploader" not in st.session_state:
        st.session_state.show_uploader = False
    if "chat_input" not in st.session_state:
        st.session_state.chat_input = ""
    if "detected_lang" not in st.session_state:
        st.session_state.detected_lang = "English"

    chat_box = st.container()
    with chat_box:
        for role, msg in st.session_state.chat_history[-40:]:
            with st.chat_message(role):
                st.write(msg)

    st.markdown(
        """
        <style>
        .chat-bottom-container{
            position:fixed;
            bottom:0;
            left:50%;
            transform:translateX(-50%);
            width:min(1100px, 95%);
            padding:10px;
            background:#111;
            border-top:2px solid #444;
            border-radius:12px 12px 0 0;
            z-index:9999;
        }
        .chat-bottom-container input[type="text"]{
            width:100%!important;
            background:#000!important;
            border:1px solid #3f3f46!important;
            color:white!important;
            padding:10px 12px!important;
            border-radius:10px!important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="chat-bottom-container">', unsafe_allow_html=True)
    with st.container():
        col_attach, col_input, col_mic, col_send, col_clear = st.columns([1, 7, 1, 1, 1])

        with col_attach:
            if st.button("📎", key="attach_btn"):
                st.session_state.show_uploader = not st.session_state.show_uploader

        with col_mic:
            warn_placeholder = st.empty()
            mic_result = mic_recorder(
                start_prompt="🎤",
                stop_prompt="⏹",
                key="mic_key",
            )
            if mic_result and "bytes" in mic_result:
                audio_bytes = io.BytesIO(mic_result["bytes"])
                audio_seg = None
                try:
                    audio_seg = AudioSegment.from_file(audio_bytes)
                except Exception:
                    try:
                        audio_bytes.seek(0)
                        audio_seg = AudioSegment.from_file(audio_bytes, format="wav")
                    except Exception:
                        warn_placeholder.warning("😕 Could not decode audio. Try again.")
                        time.sleep(3)
                        warn_placeholder.empty()
                        audio_seg = None
                if audio_seg is not None:
                    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                        audio_seg.export(tmp.name, format="wav")
                    recognizer = sr.Recognizer()
                    with sr.AudioFile(tmp.name) as src:
                        audio_data = recognizer.record(src)
                    try:
                        text = recognizer.recognize_google(audio_data, language="en-IN")
                        try:
                            lang_code = detect(text)
                            if lang_code.startswith("hi"):
                                st.session_state.detected_lang = "Hindi"
                            elif lang_code.startswith("mr") or lang_code.startswith("ma"):
                                st.session_state.detected_lang = "Marathi"
                            else:
                                st.session_state.detected_lang = "English"
                        except Exception:
                            st.session_state.detected_lang = "English"

                        st.session_state.chat_input = text  # UPDATED

                    except sr.UnknownValueError:
                        warn_placeholder.warning("😕 Could not understand. Try again.")
                        time.sleep(3)
                        warn_placeholder.empty()
                    except sr.RequestError:
                        warn_placeholder.error("🛑 Speech recognition service error.")
                        time.sleep(3)
                        warn_placeholder.empty()

        with col_input:
            st.session_state.chat_input = st.text_input(
                "",
                placeholder="Speak or type here...",
                value=st.session_state.chat_input,
                key="input_box",
                label_visibility="collapsed",
            )

        with col_send:
            send = st.button("➤", key="send_btn")

        with col_clear:
            if st.button("🗑", key="clr_btn"):
                st.session_state.chat_history.clear()
                st.session_state.chat_input = ""
                st.success("Chat cleared!")
                time.sleep(1)
                st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)

    if st.session_state.show_uploader:
        st.markdown("### 📎 Upload PDF / Image / Doc / Video")
        files = st.file_uploader(
            "Choose files",
            accept_multiple_files=True,
            type=["pdf", "png", "jpg", "jpeg", "doc", "docx", "mp4", "mov", "avi"],
            key="file_uploader_key",
        )
        if files:
            for f in files:
                name = f.name
                ext = name.split(".")[-1].lower()
                if ext == "pdf":
                    folder = "pdfs"
                elif ext in ["png", "jpg", "jpeg"]:
                    folder = "project_images"
                else:
                    folder = "uploads_misc"
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, name)
                with open(path, "wb") as out:
                    out.write(f.getbuffer())
                if ext == "pdf":
                    vectordb.add_documents(PyPDFLoader(path).load())
                    vectordb.persist()
                    st.success(f"📘 Added: {name}")
                elif ext in ["png", "jpg", "jpeg"]:
                    st.success(f"🖼 Saved: {name}")
                else:
                    st.success(f"📁 Uploaded: {name}")
            time.sleep(3)
            st.session_state.show_uploader = False
            time.sleep(1)
            st.rerun()

    if send and st.session_state.chat_input.strip():
        query = st.session_state.chat_input.strip()
        st.session_state.chat_history.append(("user", query))

        retriever = vectordb.as_retriever(search_kwargs={"k": 6})
        docs = retriever.get_relevant_documents(query)
        ctx = "\n\n".join(d.page_content[:1200] for d in docs)

        detected_lang = st.session_state.get("detected_lang", "English")
        response_instruction = {
            "Hindi": "User spoke in Hindi. Respond strictly in Hindi.",
            "Marathi": "User spoke in Marathi. Respond strictly in Marathi.",
            "English": "Respond strictly in English.",
        }

        with st.chat_message("assistant"):
            with st.spinner("Analyzing regulations..."):
                ans = generate_llm_text(
                    system_prompt=(
                        "Use Mumbai BMC, DCPR, Fire, MoEF regulations. "
                        f"{response_instruction.get(detected_lang, 'Respond strictly in English.')}"
                    ),
                    user_prompt=f"Query: {query}\n\nRelevant Context:\n{ctx}",
                    max_tokens=MAX_TOKENS,
                )
                st.write(ans)

        st.session_state.chat_history.append(("assistant", ans))
        st.session_state.chat_input = ""
# ======================================================
# Page: New Project 
# ======================================================

elif st.session_state.active_page == "New":
    st.markdown("## ✨ Start a New Mumbai Construction Project")

    with st.container():
        st.markdown("<div class='section-card'>", unsafe_allow_html=True)

        name = st.text_input(
            "Project Name *",
            placeholder="Example: G+12 Residential Tower in Borivali East..."
        )

        desc = st.text_area(
            "Project Description *",
            placeholder="Plot size, floors, FSI, usage, basements, podium, amenities, etc.",
            height=150,
        )

        d1, d2, d3 = st.columns(3)
        with d1:
            start_date = st.date_input("Start Date", key="proj_start_date")
        with d2:
            end_date = st.date_input("End Date", key="proj_end_date")
        with d3:
            notify = st.selectbox(
                "Notify via",
                ["None", "Email"],
                index=0,
                key="proj_notify",
            )

        def is_invalid_description(text: str) -> bool:
            if len(text.strip()) < 15:
                return True
            keywords = [
                "floor", "tower", "residential", "commercial", "fsi",
                "building", "bungalow", "plot", "basement", "podium",
                "amenity", "project"
            ]
            return not any(kw in text.lower() for kw in keywords)

        if st.button("⚙ Generate Compliance Checklist", use_container_width=True):
            if not name.strip() or not desc.strip():
                st.error("❗ Please fill *Project Name* and *Project Description*.")
            elif is_invalid_description(desc):
                st.warning("🚫 Provide a proper construction related description.")
            else:
                with st.spinner("Generating compliance checklist..."):
                    proj = create_project(vectordb, name.strip(), desc.strip())

                    # Store new fields
                    proj["start_date"] = start_date.isoformat()
                    proj["end_date"] = end_date.isoformat()
                    proj["notify_via"] = "mail" if notify == "Email" else "none"

                    # 🔥 FIX - Add project to session before redirecting
                    st.session_state.projects[proj["id"]] = proj

                    # Save project updates
                    safe_save_projects(st.session_state.projects)
                    st.session_state.projects = _parse_project_dates(load_projects())

                    st.session_state.selected_project_id = proj["id"]
                    st.session_state.active_page = "Checklist"

                st.success("✔ Checklist Generated! Redirecting...")
                st.rerun()

        st.markdown("</div>", unsafe_allow_html=True)

    # AUTO-NOTIFICATION LOGIC 🔔
    today = date.today()
    for _pid, proj in st.session_state.projects.items():
        try:
            project_end = normalize_date_field(proj.get("end_date"))
            notify_pref = proj.get("notify_via", "none")
            if isinstance(project_end, date) and project_end < today:
                items = proj.get("items", [])
                overdue_items = [
                    i for i in items
                    if i.get("status", "Not Completed") in ("In Progress", "Not Completed")
                ]
                if overdue_items and notify_pref == "mail" and not proj.get("notified_done", False):
                    pdf_bytes = generate_checklist_pdf(proj)
                    proj["overdue_items_summary"] = [
                        {
                            "title": i.get("title"),
                            "status": i.get("status", "Not Completed"),
                            "start_date": i.get("start_date"),
                            "end_date": i.get("end_date"),
                        } for i in overdue_items
                    ]
                    proj["overdue_pdf_bytes"] = pdf_bytes
                    trigger_notifications_for_project(proj)
                    proj["notified_done"] = True
                    safe_save_projects(st.session_state.projects)
        except:
            pass

# ==============================================================
# Page: Checklist (existing project) - FINAL UPDATED VERSION 
# ==============================================================

elif st.session_state.active_page == "Checklist":
    if not st.session_state.selected_project_id:
        st.info("Select a project from the sidebar or create a new project.")
    else:
        
        pid = st.session_state.selected_project_id
        project = st.session_state.projects[pid]
        items = project.get("items", [])

        # ============================
        # ALWAYS pull live project fields (UPDATED)
        # ============================
        project_start = normalize_date_field(project.get("start_date"))
        project_end = normalize_date_field(project.get("end_date"))
        project_notify_via = project.get("notify_via", "none") or "none"

        # ensure project-level dates stored as strings (JSON serializable)
        if isinstance(project.get("start_date"), date) and project_start:
            project["start_date"] = project_start.isoformat()
        if isinstance(project.get("end_date"), date) and project_end:
            project["end_date"] = project_end.isoformat()

        # ============================
        # Auto-generate sequential task dates (UPDATED)
        # ============================
        if items and isinstance(project_start, date) and isinstance(project_end, date):
            total_days = max(1, (project_end - project_start).days)
            per_task_days = max(1, total_days // len(items))
            current_start = project_start

            for it in items:
                # Auto notify
                if not it.get("notify_via"):
                    it["notify_via"] = project_notify_via

                # Auto start date
                if not it.get("start_date"):
                    it["start_date"] = current_start.isoformat()

                # Auto sequential end date
                if not it.get("end_date"):
                    end_dt = current_start + timedelta(days=per_task_days)
                    if end_dt > project_end:
                        end_dt = project_end
                    it["end_date"] = end_dt.isoformat()
                    current_start = end_dt

        # Push updated items into project (UPDATED)
        project["items"] = items
        st.session_state.projects[pid] = project
        safe_save_projects(st.session_state.projects)

        # ============================
        # Vibrant Status Badge Styles
        # ============================
        st.markdown("""
        <style>
        .badge-pill {
            display:inline-block;
            padding:5px 12px;
            border-radius:999px;
            font-size:12px;
            font-weight:600;
            margin:4px 0;
            color:#fff;
        }
        .completed-pill {
            background: linear-gradient(135deg, #16a34a, #22c55e);
            box-shadow:0 0 10px rgba(34,197,94,0.8);
        }
        .inprogress-pill {
            background: linear-gradient(135deg, #6d28d9, #7c3aed);
            box-shadow:0 0 10px rgba(124,58,237,0.8);
        }
        .notdone-pill {
            background: #4b5563;
            box-shadow:0 0 6px rgba(75,85,99,0.6);
        }
        .overdue-border {
            border:2px solid #dc2626;
            box-shadow:0 0 15px rgba(220,38,38,0.9);
        }
        </style>
        """, unsafe_allow_html=True)

        st.markdown("## 🗂 Compliance Checklist")

        # Main Project Block
        with st.container():
            col1, col2 = st.columns([2, 3])
            with col1:
                st.text_input("Project Name", project["name"], disabled=True)
                st.text_area("Description", project["description"], disabled=True, height=120)
            with col2:
                show_status_overview(items)

        # Search filter
        search = st.text_input("🔍 Filter items", key=f"search_{pid}")
        search_lower = search.lower().strip() if search else ""

        def match(item):
            if not search_lower:
                return True
            return any(
                search_lower in str(item.get(f, "")).lower()
                for f in ["title", "description", "key_document", "legal_source"]
            )

        msg = st.empty()
        b1, b2, b3, b4, b5 = st.columns(5)

        if b1.button("💾 Save Progress", use_container_width=True):
            update_project(project)
            with msg:
                st.success("Saved ✔")
                time.sleep(2)
            msg.empty()

        if b2.button("📣 Notify Overdue", use_container_width=True):
            trigger_notifications_for_project(project)
            with msg:
                st.success("Overdue notification email sent ✔")
                time.sleep(3)
            msg.empty()

        if b3.button("🔄 Regenerate", use_container_width=True):
            with st.spinner("Updating..."):
                items = generate_compliance_items(vectordb, project["name"], project["description"])
                project["items"] = items
                safe_save_projects(st.session_state.projects)
            st.rerun()

        
        # Export PDF + send email with PDF attached
        if b4.button("📄 Export PDF", use_container_width=True):
         pdf_bytes = generate_checklist_pdf(project)  # MUST be inside button block

         st.download_button(
         label="⬇ Download Full Checklist PDF",
         data=pdf_bytes,
         file_name=f"{project.get('name', 'Project')}_Checklist.pdf",
         mime="application/pdf",
         use_container_width=True,
        )

        # 👇 Call email function inside the button block
         trigger_notifications_for_project(project, pdf_bytes=pdf_bytes)



        if b5.button("🗑 Delete", use_container_width=True):
            del st.session_state.projects[pid]
            safe_save_projects(st.session_state.projects)
            st.session_state.active_page = "Dashboard"
            st.stop()

        groups = {"pre_construction": [], "during_construction": [], "post_construction": []}
        labels = {
            "pre_construction": "Pre-Construction",
            "during_construction": "During Construction",
            "post_construction": "Post-Construction",
        }

        today = date.today()

        # Overdue Logic (unchanged)
        for it in items:
            status = it.get("status", "Not Completed")
            end_d = normalize_date_field(it.get("end_date"))
            it["overdue"] = (
                status in ("Not Completed", "In Progress")
                and (
                    (isinstance(end_d, date) and end_d < today)
                    or (isinstance(project_end, date) and project_end < today)
                )
            )

        for it in items:
            if match(it):
                phase = it.get("phase", "pre_construction").lower().replace(" ", "_")
                groups.get(phase, groups["pre_construction"]).append(it)

        def pill(status):
            if status == "Completed":
                return "completed-pill"
            if status == "In Progress":
                return "inprogress-pill"
            return "notdone-pill"

        # Render grouped items
        for key, title in labels.items():
            arr = groups[key]
            if not arr:
                continue

            with st.expander(f"{title} – {len(arr)} items", expanded=True):
                for it in arr:
                    with st.container():
                        c1, c2 = st.columns([5, 2])

                        with c1:
                            st.subheader(it.get("title", "—"))
                            st.write(it.get("description", "—"))

                            status = it.get("status", "Not Completed")
                            start = normalize_date_field(it.get("start_date"))
                            end = normalize_date_field(it.get("end_date"))
                            notify = it.get("notify_via", project_notify_via)

                            s = start.strftime("%Y-%m-%d") if start else "—"
                            e = end.strftime("%Y-%m-%d") if end else "—"
                            overdue = it.get("overdue", False)
                            badge = pill(status)
                            label = "Overdue ⚠" if overdue else status
                            extra = "overdue-border" if overdue else ""

                            st.markdown(
                                f"""
                                <span class='badge-pill {badge} {extra}'>{label}</span>
                                &nbsp;&nbsp;&nbsp;
                                📅 <strong>Start:</strong> {s}
                                &nbsp;|&nbsp;
                                ⏳ <strong>End:</strong> {e}
                                &nbsp;|&nbsp;
                                🔔 <strong>Notify via:</strong> {notify}
                                """,
                                unsafe_allow_html=True
                            )

                        with c2:
                            opts = ("Not Completed", "In Progress", "Completed")
                            it["status"] = st.radio(
                                "Status",
                                opts,
                                index=opts.index(status) if status in opts else 0,
                                key=f"{pid}_{it['id']}"
                            )

        # ============== Summary Section ==============
        st.markdown("## 📊 Summary")

        completed_items = [i for i in items if i.get("status") == "Completed"]
        in_progress_items = [i for i in items if i.get("status") == "In Progress"]
        not_done_items = [i for i in items if i.get("status") not in ("Completed", "In Progress")]
        overdue_items = [i for i in items if i.get("overdue")]

        C = len(completed_items)
        P = len(in_progress_items)
        N = len(not_done_items)
        O = len(overdue_items)

        st.write(
            f"✅ Completed: **{C}** | ⏳ In Progress: **{P}** | ❌ Not Completed: **{N}** | ⚠ Overdue: **{O}**"
        )

        if completed_items:
            st.markdown("### ✅ All completed tasks are fully compliant.")

        if in_progress_items:
            st.markdown("### ⏳ In Progress – estimated timelines")
            for itm in in_progress_items:
                phase = itm.get("phase", "pre_construction").lower().replace(" ", "_")
                eta = "3–8 weeks" if phase == "pre_construction" else "2–4 weeks"
                st.markdown(f"- **{itm.get('title')}** ≈ **{eta}**")

        if not_done_items:
            st.markdown("### ❌ Pending – next actions")
            for itm in not_done_items:
                st.markdown(f"- **{itm.get('title')}** → complete required documents and approvals.")

# ============== Status Chart ==============
if st.session_state.active_page == "Checklist" and st.session_state.get("selected_project_id"):
    st.markdown("## 🗓 Status Chart")

    pid = st.session_state.selected_project_id
    project = st.session_state.projects.get(pid, {})
    items = project.get("items", [])

    C = len([i for i in items if i.get("status") == "Completed"])
    P = len([i for i in items if i.get("status") == "In Progress"])
    N = len([i for i in items if i.get("status") not in ("Completed", "In Progress")])
    O = len([i for i in items if i.get("overdue")])

    df = pd.DataFrame([
        {"Status": "Completed", "Count": C},
        {"Status": "In Progress", "Count": P},
        {"Status": "Not Completed", "Count": N},
        {"Status": "Overdue", "Count": O},
    ])

    status_colors = {
        "Completed": "#22c55e",
        "In Progress": "#7c3aed",
        "Not Completed": "#6b7280",
        "Overdue": "#dc2626",
    }

    fig = px.bar(
        df,
        x="Status",
        y="Count",
        text="Count",
        color="Status",
        color_discrete_map=status_colors,
        height=400,
    )
    fig.update_traces(textposition="outside")

    st.plotly_chart(fig, use_container_width=True)


# ======================================================
# Page: Dashboard 
# ======================================================

if st.session_state.active_page == "Dashboard": 

    st.markdown(
        """
        <h2 style='display:flex;align-items:center;gap:10px;'>
            <span style='font-size:25px;'>📊</span>
            Compliance Dashboard
        </h2>
        """,
        unsafe_allow_html=True,
    )
    
    stats = compute_project_stats(st.session_state.projects)

    m1, m2, m3, m4, m5 = st.columns(5)
    
    card_style = (
        "background-color:#1c1f29;padding:18px;border-radius:12px;"
        "border:1px solid #2e3442;text-align:left;"
    )
    number_style = "font-size:1.8rem;font-weight:700;color:#fff;"
    label_style = "font-size:1rem;font-weight:600;color:#d1d5db;"
    note_style = "font-size:0.75rem;color:#9ca3af;margin-top:4px;display:block;"

    with m1:
        st.markdown(
            f"<div style='{card_style}'>"
            f"<div style='{label_style}'>Total Projects</div>"
            f"<div style='{number_style}'>{stats['total_projects']}</div>"
            f"<span style='{note_style}'>Across all locations</span>"
            f"</div>",
            unsafe_allow_html=True,
        )

    with m2:
        st.markdown(
            f"<div style='{card_style}'>"
            f"<div style='{label_style}'>Checklist Items</div>"
            f"<div style='{number_style}'>{stats['total_items']}</div>"
            f"<span style='{note_style}'>Generated from law PDFs</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
    
    with m3:
        st.markdown(
            f"<div style='{card_style}'>"
            f"<div style='{label_style}'>Items Completed</div>"
            f"<div style='{number_style}'>{stats['completed']}</div>"
            f"<span style='{note_style}'>Fully compliant</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
    
    with m4:
        st.markdown(
            f"<div style='{card_style}'>"
            f"<div style='{label_style}'>Overall Completion</div>"
            f"<div style='{number_style}'>{stats['completion_rate']}%</div>"
            f"<span style='{note_style}'>Across all projects</span>"
            f"</div>",
            unsafe_allow_html=True,
        )

    with m5:
        st.markdown(
            f"<div style='{card_style}'>"
            f"<div style='{label_style}'>Overdue Items</div>"
            f"<div style='{number_style}'>{stats['overdue']}</div>"
            f"<span style='{note_style}'>Need urgent action</span>"
            f"</div>",
            unsafe_allow_html=True,
        )

    st.markdown(
        "<h3 style='margin-top:30px;display:flex;align-items:center;gap:6px;'>"
        "📁 Projects"
        "</h3>",
        unsafe_allow_html=True,
    )

    if not st.session_state.projects:
        st.markdown(
            """
            <div style='background:#132035;color:#cbd5e1;
                        padding:16px;border-radius:10px;border:1px solid #192639;'>
                No projects yet. Use <b>New Project</b> to create one.
            </div>
            """,
            unsafe_allow_html=True,
        )
    
    else:
        for pid, proj in st.session_state.projects.items():
            items = proj.get("items", [])
            total = len(items)
            completed = sum(1 for i in items if i.get("status") == "Completed")
            rate = int((completed / total) * 100) if total > 0 else 0

            st.markdown(
                f"""
                <div style='background-color:#111827;
                            border:1px solid #1f2937;
                            border-radius:10px;
                            padding:14px;
                            margin-bottom:10px;
                            display:flex;
                            justify-content:space-between;
                            align-items:center;
                            gap:10px;'>
                    <div style='color:#e5e7eb;font-size:0.95rem;'>
                        <b>🏗 {proj['name']}</b><br>
                        <span style='font-size:0.75rem;color:#9ca3af;'>
                        Items: {total} · Completed: {completed} ({rate}%)
                        </span>
                    </div>
                    <span style='font-size:0.75rem;color:#9ca3af;
                                 max-width:260px;white-space:nowrap;
                                 overflow:hidden;text-overflow:ellipsis;'>
                        {proj.get('description','')}
                    </span>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("### 🗓 Status Chart")

    today = date.today()

    status_colors = {
        "Completed": "#16a34a",
        "In Progress": "#7c3aed",
        "Not Completed": "#4b5563",
        "Overdue": "#dc2626",
    }

    status_counts = {k: 0 for k in status_colors.keys()}

    def is_overdue(item):
        end_date = normalize_date_field(item.get("end_date"))
        status = item.get("status", "Not Completed")
        return (
            isinstance(end_date, date)
            and end_date < today
            and status != "Completed"
        )

    for proj in st.session_state.projects.values():
        for item in proj.get("items", []):
            if is_overdue(item):
                status_counts["Overdue"] += 1
            else:
                st_label = item.get("status", "Not Completed")
                if st_label not in status_counts:
                    st_label = "Not Completed"
                status_counts[st_label] += 1

    df_status = pd.DataFrame([
        {"Status": s, "Count": c}
        for s, c in status_counts.items() if c > 0
    ])

    if not df_status.empty:
        fig_status = px.pie(
            df_status,
            values="Count",
            names="Status",
            hole=0.35,
            color="Status",
            color_discrete_map=status_colors,
        )
        fig_status.update_traces(textinfo="label+percent+value")
        st.plotly_chart(fig_status, use_container_width=True)

        selected_status = st.radio(
            "Click status to view tasks:",
            ["📌 All"] + df_status["Status"].tolist(),
            horizontal=True,
            key="dashboard_status_filter"
        )

        filtered_tasks = []
        for proj in st.session_state.projects.values():
            for item in proj.get("items", []):
                task_is_overdue = is_overdue(item)
                status = item.get("status", "Not Completed")

                if selected_status == "📌 All":
                    filtered_tasks.append((proj["name"], item))
                elif selected_status == "Overdue" and task_is_overdue:
                    filtered_tasks.append((proj["name"], item))
                elif selected_status == status:
                    filtered_tasks.append((proj["name"], item))

        view_options = ["Default", "Project Only", "Title Only", "Status Only", "None"]

        col_l, col_r = st.columns([2.4, 1])

        with col_l:
            st.markdown(f"<h4>Showing {len(filtered_tasks)} tasks:</h4>", unsafe_allow_html=True)

        with col_r:
            view_choice = st.selectbox("", view_options, key="dashboard_view_choice")

        if view_choice != "None":

            for proj_name, item in filtered_tasks:
                if view_choice == "Project Only":
                    st.write(f"- {proj_name}")
                elif view_choice == "Title Only":
                    st.write(f"- {item.get('title')}")
                elif view_choice == "Status Only":
                    st.write(f"- {item.get('title')} ({item.get('status')})")
                else:
                    st.markdown(
                        f"""
                        <div style='background:#111827;border:1px solid #2f3542;
                            padding:8px;border-radius:8px;margin-bottom:4px;'>
                            <b>{item.get('title')}</b> — 
                            <span style='color:#9ca3af'>{proj_name}</span><br>
                            <small>
                                Status: {item.get('status', 'Not Completed')} |
                                Start: {item.get('start_date', '—')} |
                                End: {item.get('end_date', '—')}
                            </small>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

            # ---------------------------
            # UPDATED PDF GENERATION CODE
            # ---------------------------

            buffer = io.BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=A4)
            styles = getSampleStyleSheet()
            story = []

            story.append(Paragraph("Filtered Compliance Tasks Report", styles["Title"]))
            story.append(Spacer(1, 12))

            for proj_name, item in filtered_tasks:
                txt = (
                    f"• <b>{proj_name}</b> — {item.get('title', '')}<br/>"
                    f"Status: {item.get('status', 'Not Completed')}<br/>"
                    f"Start: {item.get('start_date', '—')} | "
                    f"End: {item.get('end_date', '—')}"
                )
                story.append(Paragraph(txt, styles["Normal"]))
                story.append(Spacer(1, 10))

            doc.build(story)
            pdf_bytes = buffer.getvalue()

            col_dl, _ = st.columns(2)

            with col_dl:
                st.download_button(
                    label="📄 Download Filtered Tasks PDF",
                    data=pdf_bytes,
                    file_name="Filtered_Tasks_Report.pdf",
                    mime="application/pdf",
                    key="download_filtered_pdf_btn"
                )

    else:
        st.caption("Add checklist items and update their status to view the status chart.")
