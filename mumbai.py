# ======================================================
# 🏗 Mumbai Construction Compliance Assistant
# ======================================================

import os
import json

import uuid
import re
from typing import Dict, List, Any, Optional
from datetime import date

from dotenv import load_dotenv
from anthropic import Anthropic

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import Chroma
from langchain_core.embeddings import Embeddings
from sentence_transformers import SentenceTransformer
from langchain_core.prompts import ChatPromptTemplate

# ======================================================
# Paths & Config
# ======================================================

PDF_DIR = "pdfs"
VECTOR_DB_DIR = "chroma_db"
PROJECTS_FILE = "projects.json"

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
RETRIEVER_K = 8

# ======================================================
# Load ENV
# ======================================================

load_dotenv()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
ANTHROPIC_VERSION = os.getenv("ANTHROPIC_VERSION")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "1024"))

EMAIL_USER = os.getenv("EMAIL_USER")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
NOTIFY_EMAIL_TO = os.getenv("NOTIFY_EMAIL_TO")


_missing = [
    name
    for name, val in {
        "ANTHROPIC_API_KEY": ANTHROPIC_API_KEY,
        "ANTHROPIC_VERSION": ANTHROPIC_VERSION,
        "ANTHROPIC_MODEL": ANTHROPIC_MODEL,
        "MAX_TOKENS": MAX_TOKENS,
    }.items()
    if not val
]
if _missing:
    raise RuntimeError(
        f"Missing required environment variables: {', '.join(_missing)}"
    )


# ======================================================
# Anthropic Client (cached)
# ======================================================
_client: Optional[Anthropic] = None


def get_anthropic_client() -> Anthropic:
    global _client
    if _client is None:
        _client = Anthropic(
            api_key=ANTHROPIC_API_KEY,
            default_headers={"anthropic-version": ANTHROPIC_VERSION},
        )
    return _client


def generate_llm_text(system_prompt: str, user_prompt: str, max_tokens: Optional[int] = None) -> str:
    client = get_anthropic_client()
    response = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=max_tokens or MAX_TOKENS,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    text_parts = [block.text for block in response.content if getattr(block, "type", None) == "text"]
    return "\n".join(text_parts).strip()


# ======================================================
# Embeddings (SentenceTransformer)
# ======================================================
class SentenceTransformerEmbeddings(Embeddings):
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.embedding_model = SentenceTransformer(model_name)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self.embedding_model.encode(texts, batch_size=16).tolist()

    def embed_query(self, text: str) -> List[float]:
        return self.embedding_model.encode([text])[0].tolist()


_embeddings: Optional[SentenceTransformerEmbeddings] = None
_vectordb: Optional[Chroma] = None


def _get_embeddings() -> SentenceTransformerEmbeddings:
    global _embeddings
    if _embeddings is None:
        _embeddings = SentenceTransformerEmbeddings()
    return _embeddings


# ======================================================
# Vector DB Builder
# ======================================================
def build_or_load_vectorstore() -> Chroma:
    global _vectordb
    if _vectordb is not None:
        return _vectordb

    os.makedirs(PDF_DIR, exist_ok=True)
    os.makedirs(VECTOR_DB_DIR, exist_ok=True)

    embeddings = _get_embeddings()

    # Load existing DB if present
    if os.listdir(VECTOR_DB_DIR):
        _vectordb = Chroma(
            collection_name="mumbai_compliance_rules",
            embedding_function=embeddings,
            persist_directory=VECTOR_DB_DIR,
        )
        return _vectordb

    # Build new DB
    docs = []
    for f in os.listdir(PDF_DIR):
        if f.lower().endswith(".pdf"):
            try:
                loader = PyPDFLoader(os.path.join(PDF_DIR, f))
                docs.extend(loader.load())
            except Exception as e:
                print(f"⚠ Error loading PDF {f}: {e}")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(docs)

    _vectordb = Chroma(
        collection_name="mumbai_compliance_rules",
        embedding_function=embeddings,
        persist_directory=VECTOR_DB_DIR,
    )

    if chunks:
        _vectordb.add_documents(chunks)
        _vectordb.persist()

    return _vectordb


# ======================================================
# Prompt Template
# ======================================================
CHECKLIST_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are an expert in Mumbai construction laws (DCPR 2034, NBC 2016, Fire Act, MoEF, BMC Rules). "
            "Generate a compliance checklist. Respond ONLY in valid JSON.",
        ),
        (
            "user",
            "Project Name: {project_name}\n"
            "Description: {project_description}\n\n"
            "Retrieved Regulations:\n{context}\n\n"
            "Respond ONLY JSON with 'items' array. "
            "Each item must include id, title, phase, description, key_document, legal_source, must_before_next_stage",
        ),
    ]
)


# ======================================================
# JSON Cleaner
# ======================================================
def _extract_json_block(text: str) -> str:
    text = text.strip()

    # Remove any code block wrappers
    text = re.sub(r"```json|```", "", text, flags=re.IGNORECASE).strip()

    # Try to extract a JSON object or array
    match = re.search(r"(\{.*\}|\[.*\])", text, flags=re.DOTALL)
    if match:
        candidate = match.group(1)
        try:
            json.loads(candidate)
            return candidate
        except Exception:
            pass

    # Last fallback – try entire text
    try:
        json.loads(text)
        return text
    except Exception:
        return "{}"


# ======================================================
# Checklist Generation
# ======================================================
def generate_compliance_items(
    vectordb: Chroma, name: str, desc: str
) -> List[Dict[str, Any]]:
    retriever = vectordb.as_retriever(search_kwargs={"k": RETRIEVER_K})
    docs = retriever.get_relevant_documents(desc)
    context = "\n\n".join(d.page_content[:1200] for d in docs)

    messages = CHECKLIST_PROMPT.format_messages(
        project_name=name,
        project_description=desc,
        context=context or "General Mumbai regulations.",
    )

    role_map = {"system": "system", "human": "user", "ai": "assistant"}
    messages_payload = [
        {"role": role_map.get(m.type, "user"), "content": m.content}
        for m in messages
    ]

    system_prompt = next((m["content"] for m in messages_payload if m["role"] == "system"), "")
    user_prompt = "\n\n".join(m["content"] for m in messages_payload if m["role"] == "user")
    content = generate_llm_text(system_prompt=system_prompt, user_prompt=user_prompt)
    content = _extract_json_block(content)

    try:
        data = json.loads(content)
    except Exception:
        print("❌ AI returned invalid JSON:", content)
        return []

    items = data.get("items", [])
    if not isinstance(items, list):
        return []

    for item in items:
        item["id"] = item.get("id", str(uuid.uuid4()))
        item.setdefault("status", "Not Completed")

    return items


# ======================================================
# Projects DB
# ======================================================
def load_projects() -> Dict[str, Any]:
    if not os.path.exists(PROJECTS_FILE):
        return {}
    try:
        with open(PROJECTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        print("⚠ Invalid projects.json — resetting")
        return {}


def save_projects(projects: Dict[str, Any]) -> None:
    with open(PROJECTS_FILE, "w", encoding="utf-8") as f:
        json.dump(projects, f, indent=2, ensure_ascii=False)


def create_project(vectordb: Chroma, name: str, desc: str) -> Dict[str, Any]:
    pid = str(uuid.uuid4())
    items = generate_compliance_items(vectordb, name, desc)

    proj: Dict[str, Any] = {
        "id": pid,
        "name": name,
        "description": desc,
        "items": items,
    }

    projects = load_projects()
    projects[pid] = proj
    save_projects(projects)
    return proj


def update_project(project: Dict[str, Any]) -> None:
    projects = load_projects()

    for item in project.get("items", []):
        for fld in ("start_date", "end_date"):
            if isinstance(item.get(fld), date):
                item[fld] = item[fld].isoformat()

    projects[project["id"]] = project
    save_projects(projects)
