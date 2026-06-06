🏗 Mumbai Construction Compliance Assistant:

AI-Driven Regulatory Checklist & Monitoring System for Mumbai Construction Projects

The Mumbai Construction Compliance Assistant automates compliance tracking for projects across Mumbai under:

  1) DCPR 2034
  2) NBC 2016
  3) Fire Act
  4) MoEF Guidelines
  5) BMC Laws & Circulars

It combines Anthropic Claude, RAG (Vector Search), Google Drive storage, and Email automation into one centralized streamlit dashboard.


🚀 Key Features:

1) AI-generated compliance checklist based on project details
2) Upload PDFs, images, and documents → auto extracts insights
3) Overdue compliance alert emails (with attached PDF report)
4) Voice-enabled chatbot (Hindi, Marathi & English intelligent reply)
5) Fully interactive checklist management & completion tracking
6) PDF export of project compliance status
7) Secure Google Drive document storage
8) Local persistent project saving


📌 Project Structure:

📂 Project Root
├── mumbai.py               # Core backend AI, vector search & compliance logic
├── app.py                  # Main Streamlit UI web application
├── projects.json           # Local projects DB (auto-generated)
├── chroma_db/              # Vector DB (auto-generated)
├── pdfs/                   # Uploaded rule/permit PDFs
├── project_images/         # Uploaded images/screenshots
├── project_files/          # Uploaded misc files
├── .env                    # Secret Anthropic credentials
└── requirements.txt        # Dependencies


🛠️ Installation: 
  
1) Recommended: python>=3.11.4 version

2) Clone the Repository:
   
   git clone https://github.com/<your-username>/<your-repo>.git
   cd <your-repo>


3) Create and Activate Virtual Environment:

    python -m venv venv
    source venv/bin/activate  # Linux / Mac
    venv\Scripts\activate     # Windows

4) Install Requirements:

    pip install -r requirements.txt


🔑 Environment Setup:

Create a .env file in the project root:

ANTHROPIC_API_KEY=YOUR_KEY
ANTHROPIC_VERSION=2023-06-01
ANTHROPIC_MODEL=claude-sonnet-4-6
MAX_TOKENS=1024

EMAIL_USER="your@gmail.com"
EMAIL_PASSWORD="your-app-password"
NOTIFY_EMAIL_TO="alert@example.com"


☁ Google Drive Credentials

  📌Create file: .streamlit/secrets.toml

Add your Service Account Details in: .streamlit/secrets.toml

   GOOGLE_DRIVE_FOLDER_ID = "YOUR-DRIVE-FOLDER-ID"

   [gcp_service_account]
   type = "service_account"
   project_id = "mumbai-compliance-app"
   private_key_id = "..."
   private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
   client_email = "..."
   client_id = "..."
   auth_uri = "https://accounts.google.com/o/oauth2/auth"
   token_uri = "https://oauth2.googleapis.com/token"
   auth_provider_x509_cert_url = "https://www.googleapis.com/oauth2/v1/certs"
   client_x509_cert_url = "https://www.googleapis.com/robot/v1/metadata/x509/..."
   universe_domain = "googleapis.com"

Your project will securely upload documents here ✨


🖥️ System Dependencies (Required for Audio Features):

This application includes speech-to-text (voice input) support.
To enable this feature properly, ensure the following dependencies are installed on your system:

🔊 Audio Processing Requirements

Tool / Package ----> Purpose ----> Install Guide

1) FFmpeg ----> Required by pydub to process audio files ----> Windows: choco install ffmpeg , Mac: brew install ffmpeg , Ubuntu: sudo apt install ffmpeg

2) PortAudio (optional on some systems) ----> Needed by SpeechRecognition for microphone / audio I/O ----> Ubuntu: sudo apt-get install portaudio19-dev

3) PyAudio (optional) ----> Fallback dependency for some recording setups ----> Windows Wheel: https://www.lfd.uci.edu/~gohlke/pythonlibs/#pyaudio , Linux/Mac: pip install pyaudio

4) Note:
streamlit-mic-recorder works directly inside the browser,
but FFmpeg is still required to process audio recordings correctly.


▶ Run the App:

streamlit run app.py

Then open browser →
👉 http://localhost:8501


🎯 How It Works (Flow Diagram):

User Inputs Project Data
     ↓
Azure AI Generates Compliance Checklist from RAG Search
     ↓
Chroma Vector DB Stores Regulatory Content
     ↓
Dashboard Displays Status & Progress
     ↓
Email Notification Sent for Overdue Items (PDF attached)



🧩 Core Functional Modules:

1) Module ----> Purpose                                       
2) mumbai.py ----> AI checklist creation, vector DB, JSON persistence, Azure API
3) app.py ----> Main dashboard, chatbot, UI components, upload & email
4) ChromaDB  ----> Vector embeddings of regulation PDFs
5) Anthropic Claude  ----> Legal context-based checklist generation
6) Google Drive API  ----> Cloud storage for uploaded docs


📬 Email Notifications:

1) Automatically sends alerts when:
     Project end date passed and tasks remain incomplete
     Specific items become overdue
2) Includes: 📎 Automated Compliance Summary PDF Attachments


💡 Future Enhancements

 🚧 Planned improvements:

   1) Auto-generate BMC submission forms

   2) Digital signature workflow

   3) Multi-user access (Admin & Engineer roles)

   4) Real-time compliance scoring system


🤝 Contribution Guide

   Contributions welcome!
  1) Fork → Improve → Pull Request
  2) Follow PEP8 code formatting
  3) Avoid committing .env/secrets to Git and sensitive credentials


📜 License

1) This project is licensed for educational and research use.
2) For commercial deployment → contact the project owner.


✨ Developed By:

**Nikita Pachkate**  
Data Scientist & AI Project Developer

