# Offline AI System — Setup Guide

A fully offline AI desktop app for Windows.
Works without internet after initial setup.

---

## Prerequisites

- Windows 10/11
- Python 3.11+ → https://python.org
- Ollama → https://ollama.com (download and install)

---

## Step 1 — Install Ollama and pull models

Open PowerShell and run:

```powershell
# Pull the text model (for chat + summarization) — ~4.7 GB
ollama pull llama3.1

# Pull the vision model (for image analysis) — ~4.5 GB
ollama pull llava
```

This is the ONLY time you need internet. After this, everything is offline.

---

## Step 2 — Set up Python environment

```powershell
cd offline-ai-app
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

---

## Step 3 — Run the app

```powershell
python main.py
```

The app will:
1. Start the backend server automatically on port 8000
2. Open the desktop window
3. Show "Backend online" in the status bar when ready

---

## Step 4 — Package as a Windows .exe (optional)

```powershell
pyinstaller --onefile --windowed --name "OfflineAI" main.py
```

Your `.exe` will be in the `dist/` folder. Copy it along with `backend.py` to distribute.

---

## How to use each tab

### Chat tab
- Type any question and press Enter or click Send
- The AI remembers context within a session
- Click Clear to reset the conversation

### Summarize tab
- Click Browse and select a PDF or TXT file
- Click Summarize Document
- Wait 30–120 seconds depending on file length

### Image Analysis tab
- Click Load Image and select a PNG/JPG
- Optionally type a specific question (e.g. "What objects are in this image?")
- Click Analyze Image

---

## Switching models

Edit `backend.py` line 19–20:

```python
CHAT_MODEL   = "mistral"     # or "llama3.1", "gemma2"
VISION_MODEL = "llava"       # or "moondream"
```

Available models: https://ollama.com/library

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "Backend offline" in status bar | Run `python backend.py` manually in a terminal |
| Model not found error | Run `ollama pull llama3.1` in terminal |
| Slow responses | Normal for large models — use `mistral` (smaller/faster) |
| Port 8000 in use | Change port in both `backend.py` and `main.py` |
