"""
Offline AI Backend — FastAPI
Handles: Chat, Document Summarization, Image Analysis
All inference is done via Ollama running locally.
"""

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import ollama
import fitz  # PyMuPDF
import sqlite3
import base64
import os
import json
from datetime import datetime
from langchain_text_splitters import RecursiveCharacterTextSplitter
import chromadb

app = FastAPI(title="Offline AI System", version="1.0.0")

# Allow the PyQt UI to call this backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ----- Config -----
CHAT_MODEL = "tinyllama"  # change to "mistral" if preferred
VISION_MODEL = "moondream"
DB_PATH      = "chat_history.db"

# ----- Database setup -----
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            role      TEXT NOT NULL,
            content   TEXT NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

init_db()

# ----- ChromaDB (vector store for document search) -----
chroma_client = chromadb.Client()
doc_collection = chroma_client.get_or_create_collection("documents")

# ----- In-memory chat history -----
conversation_history = []


# ============================================================
# ENDPOINT 1 — Chat (text Q&A)
# ============================================================
class ChatRequest(BaseModel):
    message: str
    use_history: bool = True

@app.post("/chat")
def chat(req: ChatRequest):
    if req.use_history:
        conversation_history.append({"role": "user", "content": req.message})
        messages = conversation_history
    else:
        messages = [{"role": "user", "content": req.message}]

    try:
        response = ollama.chat(model=CHAT_MODEL, messages=messages)
        reply = response["message"]["content"]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ollama error: {str(e)}")

    if req.use_history:
        conversation_history.append({"role": "assistant", "content": reply})

    # Save to SQLite
    conn = sqlite3.connect(DB_PATH)
    ts = datetime.now().isoformat()
    conn.execute("INSERT INTO messages (role, content, timestamp) VALUES (?,?,?)",
                 ("user", req.message, ts))
    conn.execute("INSERT INTO messages (role, content, timestamp) VALUES (?,?,?)",
                 ("assistant", reply, ts))
    conn.commit()
    conn.close()

    return {"reply": reply}


# ============================================================
# ENDPOINT 2 — Document Summarization
# ============================================================
@app.post("/summarize")
async def summarize(file: UploadFile = File(...)):
    content = await file.read()
    text = ""

    # Extract text from PDF
    if file.filename.endswith(".pdf"):
        doc = fitz.open(stream=content, filetype="pdf")
        for page in doc:
            text += page.get_text()
    # Plain text files
    elif file.filename.endswith(".txt"):
        text = content.decode("utf-8", errors="ignore")
    else:
        raise HTTPException(status_code=400, detail="Only .pdf and .txt files supported")

    if not text.strip():
        raise HTTPException(status_code=400, detail="Could not extract text from file")

    # Chunk for long docs, summarize each chunk then combine
    splitter = RecursiveCharacterTextSplitter(chunk_size=3000, chunk_overlap=200)
    chunks = splitter.split_text(text)

    if len(chunks) == 1:
        prompt = f"Summarize this document concisely:\n\n{chunks[0]}"
        response = ollama.chat(model=CHAT_MODEL,
                               messages=[{"role": "user", "content": prompt}])
        summary = response["message"]["content"]
    else:
        # Map-reduce style summarization
        partial_summaries = []
        for i, chunk in enumerate(chunks[:6]):  # cap at 6 chunks for speed
            prompt = f"Summarize this section (part {i+1}):\n\n{chunk}"
            resp = ollama.chat(model=CHAT_MODEL,
                               messages=[{"role": "user", "content": prompt}])
            partial_summaries.append(resp["message"]["content"])

        combined = "\n\n".join(partial_summaries)
        final_prompt = f"Combine these section summaries into a single coherent summary:\n\n{combined}"
        final_resp = ollama.chat(model=CHAT_MODEL,
                                 messages=[{"role": "user", "content": final_prompt}])
        summary = final_resp["message"]["content"]

    # Also store document in vector DB for later retrieval
    doc_collection.add(
        documents=[text[:5000]],
        ids=[file.filename + "_" + datetime.now().isoformat()]
    )

    return {"filename": file.filename, "summary": summary, "pages": len(chunks)}


# ============================================================
# ENDPOINT 3 — Image Analysis
# ============================================================
class ImageRequest(BaseModel):
    image_base64: str   # base64 encoded image
    question: str = "Describe what you see in this image in detail."

@app.post("/analyze-image")
def analyze_image(req: ImageRequest):
    try:
        response = ollama.chat(
            model=VISION_MODEL,
            messages=[{
                "role": "user",
                "content": req.question,
                "images": [req.image_base64]
            }]
        )
        return {"analysis": response["message"]["content"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Vision model error: {str(e)}")


# ============================================================
# ENDPOINT 4 — Chat history
# ============================================================
@app.get("/history")
def get_history(limit: int = 50):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT role, content, timestamp FROM messages ORDER BY id DESC LIMIT ?",
        (limit,)
    ).fetchall()
    conn.close()
    return {"messages": [{"role": r, "content": c, "timestamp": t} for r, c, t in reversed(rows)]}


@app.delete("/history")
def clear_history():
    global conversation_history
    conversation_history = []
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM messages")
    conn.commit()
    conn.close()
    return {"status": "cleared"}


# ============================================================
# ENDPOINT 5 — Health check
# ============================================================
@app.get("/health")
def health():
    try:
        models = ollama.list()
        available = [m["name"] for m in models.get("models", [])]
        return {"status": "ok", "models_available": available}
    except Exception:
        return {"status": "ollama_not_running", "models_available": []}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
