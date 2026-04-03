"""
Offline AI Desktop App — PyQt6 UI
Three tabs: Chat, Document Summarizer, Image Analyzer
Communicates with the local FastAPI backend on port 8000.
"""

import sys
import os
import base64
import json
import threading
import subprocess
import requests
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QTextEdit, QLineEdit, QPushButton, QLabel,
    QFileDialog, QScrollArea, QSplitter, QStatusBar, QFrame
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QPixmap, QFont, QPalette, QColor

BACKEND_URL = "http://127.0.0.1:8000"


# ============================================================
# Worker threads (so UI doesn't freeze during AI inference)
# ============================================================
class ChatWorker(QThread):
    result = pyqtSignal(str)
    error  = pyqtSignal(str)

    def __init__(self, message):
        super().__init__()
        self.message = message

    def run(self):
        try:
            resp = requests.post(f"{BACKEND_URL}/chat",
                                 json={"message": self.message},
                                 timeout=300)
            data = resp.json()
            self.result.emit(data.get("reply", "No response"))
        except Exception as e:
            self.error.emit(str(e))


class SummarizeWorker(QThread):
    result = pyqtSignal(str, str)  # (filename, summary)
    error  = pyqtSignal(str)

    def __init__(self, filepath):
        super().__init__()
        self.filepath = filepath

    def run(self):
        try:
            with open(self.filepath, "rb") as f:
                filename = os.path.basename(self.filepath)
                resp = requests.post(
                    f"{BACKEND_URL}/summarize",
                    files={"file": (filename, f)},
                    timeout=600
                )
            data = resp.json()
            self.result.emit(data.get("filename", filename),
                             data.get("summary", "No summary returned"))
        except Exception as e:
            self.error.emit(str(e))


class ImageWorker(QThread):
    result = pyqtSignal(str)
    error  = pyqtSignal(str)

    def __init__(self, image_path, question):
        super().__init__()
        self.image_path = image_path
        self.question = question

    def run(self):
        try:
            with open(self.image_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("utf-8")
            resp = requests.post(f"{BACKEND_URL}/analyze-image",
                                 json={"image_base64": b64, "question": self.question},
                                 timeout=600)
            data = resp.json()
            self.result.emit(data.get("analysis", "No analysis returned"))
        except Exception as e:
            self.error.emit(str(e))


# ============================================================
# Chat Tab
# ============================================================
class ChatTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        # Chat history display
        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self.chat_display.setFont(QFont("Segoe UI", 10))
        self.chat_display.setStyleSheet("""
            QTextEdit {
                background: #1e1e2e;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 8px;
                padding: 8px;
            }
        """)
        layout.addWidget(self.chat_display)

        # Input row
        input_row = QHBoxLayout()
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Ask anything...")
        self.input_field.setFont(QFont("Segoe UI", 10))
        self.input_field.setStyleSheet("""
            QLineEdit {
                background: #313244;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 10pt;
            }
            QLineEdit:focus { border-color: #89b4fa; }
        """)
        self.input_field.returnPressed.connect(self.send_message)

        self.send_btn = QPushButton("Send")
        self.send_btn.setFixedWidth(80)
        self.send_btn.setStyleSheet("""
            QPushButton {
                background: #89b4fa;
                color: #1e1e2e;
                border: none;
                border-radius: 8px;
                padding: 8px;
                font-weight: bold;
            }
            QPushButton:hover   { background: #74c7ec; }
            QPushButton:disabled { background: #45475a; color: #585b70; }
        """)
        self.send_btn.clicked.connect(self.send_message)

        clear_btn = QPushButton("Clear")
        clear_btn.setFixedWidth(70)
        clear_btn.setStyleSheet("""
            QPushButton {
                background: #45475a;
                color: #cdd6f4;
                border: none;
                border-radius: 8px;
                padding: 8px;
            }
            QPushButton:hover { background: #585b70; }
        """)
        clear_btn.clicked.connect(self.clear_chat)

        input_row.addWidget(self.input_field)
        input_row.addWidget(self.send_btn)
        input_row.addWidget(clear_btn)
        layout.addLayout(input_row)

        self.worker = None

    def send_message(self):
        msg = self.input_field.text().strip()
        if not msg:
            return

        self.append_message("You", msg, "#89b4fa")
        self.input_field.clear()
        self.send_btn.setEnabled(False)
        self.send_btn.setText("...")

        self.worker = ChatWorker(msg)
        self.worker.result.connect(self.on_response)
        self.worker.error.connect(self.on_error)
        self.worker.start()

    def on_response(self, reply):
        self.append_message("AI", reply, "#a6e3a1")
        self.send_btn.setEnabled(True)
        self.send_btn.setText("Send")

    def on_error(self, err):
        self.append_message("Error", f"Could not connect to backend: {err}", "#f38ba8")
        self.send_btn.setEnabled(True)
        self.send_btn.setText("Send")

    def append_message(self, role, text, color):
        self.chat_display.append(
            f'<span style="color:{color};font-weight:bold;">{role}:</span> '
            f'<span style="color:#cdd6f4;">{text}</span><br>'
        )

    def clear_chat(self):
        self.chat_display.clear()
        try:
            requests.delete(f"{BACKEND_URL}/history", timeout=5)
        except Exception:
            pass


# ============================================================
# Document Summarizer Tab
# ============================================================
class SummarizeTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # File selector row
        file_row = QHBoxLayout()
        self.file_label = QLabel("No file selected")
        self.file_label.setStyleSheet("color: #a6adc8; font-size: 10pt;")
        browse_btn = QPushButton("Browse PDF / TXT")
        browse_btn.setStyleSheet("""
            QPushButton {
                background: #cba6f7;
                color: #1e1e2e;
                border: none;
                border-radius: 8px;
                padding: 8px 14px;
                font-weight: bold;
            }
            QPushButton:hover { background: #b4befe; }
        """)
        browse_btn.clicked.connect(self.browse_file)
        file_row.addWidget(browse_btn)
        file_row.addWidget(self.file_label)
        file_row.addStretch()
        layout.addLayout(file_row)

        # Summarize button
        self.summarize_btn = QPushButton("Summarize Document")
        self.summarize_btn.setEnabled(False)
        self.summarize_btn.setStyleSheet("""
            QPushButton {
                background: #89b4fa;
                color: #1e1e2e;
                border: none;
                border-radius: 8px;
                padding: 10px;
                font-weight: bold;
                font-size: 10pt;
            }
            QPushButton:hover   { background: #74c7ec; }
            QPushButton:disabled { background: #45475a; color: #585b70; }
        """)
        self.summarize_btn.clicked.connect(self.summarize)
        layout.addWidget(self.summarize_btn)

        # Output
        out_label = QLabel("Summary:")
        out_label.setStyleSheet("color: #a6e3a1; font-weight: bold; font-size: 10pt;")
        layout.addWidget(out_label)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(QFont("Segoe UI", 10))
        self.output.setStyleSheet("""
            QTextEdit {
                background: #1e1e2e;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        layout.addWidget(self.output)
        self.filepath = None
        self.worker = None

    def browse_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Document",
                                              "", "Documents (*.pdf *.txt)")
        if path:
            self.filepath = path
            self.file_label.setText(os.path.basename(path))
            self.summarize_btn.setEnabled(True)

    def summarize(self):
        if not self.filepath:
            return
        self.output.setPlainText("Summarizing... this may take a minute.")
        self.summarize_btn.setEnabled(False)

        self.worker = SummarizeWorker(self.filepath)
        self.worker.result.connect(self.on_summary)
        self.worker.error.connect(self.on_error)
        self.worker.start()

    def on_summary(self, filename, summary):
        self.output.setPlainText(f"=== {filename} ===\n\n{summary}")
        self.summarize_btn.setEnabled(True)

    def on_error(self, err):
        self.output.setPlainText(f"Error: {err}")
        self.summarize_btn.setEnabled(True)


# ============================================================
# Image Analyzer Tab
# ============================================================
class ImageTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # Top row — image pick + preview
        top = QHBoxLayout()

        left = QVBoxLayout()
        browse_btn = QPushButton("Load Image")
        browse_btn.setStyleSheet("""
            QPushButton {
                background: #f38ba8;
                color: #1e1e2e;
                border: none;
                border-radius: 8px;
                padding: 8px 14px;
                font-weight: bold;
            }
            QPushButton:hover { background: #eba0ac; }
        """)
        browse_btn.clicked.connect(self.browse_image)
        left.addWidget(browse_btn)

        self.question_input = QLineEdit()
        self.question_input.setPlaceholderText("Ask about the image (or leave blank)...")
        self.question_input.setStyleSheet("""
            QLineEdit {
                background: #313244;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 8px;
                padding: 8px;
            }
            QLineEdit:focus { border-color: #f38ba8; }
        """)
        left.addWidget(self.question_input)

        self.analyze_btn = QPushButton("Analyze Image")
        self.analyze_btn.setEnabled(False)
        self.analyze_btn.setStyleSheet("""
            QPushButton {
                background: #89b4fa;
                color: #1e1e2e;
                border: none;
                border-radius: 8px;
                padding: 10px;
                font-weight: bold;
            }
            QPushButton:hover    { background: #74c7ec; }
            QPushButton:disabled { background: #45475a; color: #585b70; }
        """)
        self.analyze_btn.clicked.connect(self.analyze)
        left.addWidget(self.analyze_btn)
        left.addStretch()

        # Image preview
        self.image_label = QLabel("No image loaded")
        self.image_label.setFixedSize(260, 200)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet("""
            QLabel {
                background: #313244;
                color: #585b70;
                border: 1px solid #45475a;
                border-radius: 8px;
            }
        """)

        top.addLayout(left)
        top.addWidget(self.image_label)
        layout.addLayout(top)

        # Result
        out_label = QLabel("Analysis:")
        out_label.setStyleSheet("color: #f38ba8; font-weight: bold; font-size: 10pt;")
        layout.addWidget(out_label)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(QFont("Segoe UI", 10))
        self.output.setStyleSheet("""
            QTextEdit {
                background: #1e1e2e;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        layout.addWidget(self.output)

        self.image_path = None
        self.worker = None

    def browse_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Image",
                                              "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self.image_path = path
            pix = QPixmap(path).scaled(250, 190, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
            self.image_label.setPixmap(pix)
            self.analyze_btn.setEnabled(True)

    def analyze(self):
        if not self.image_path:
            return
        question = self.question_input.text().strip() or "Describe what you see in this image in detail."
        self.output.setPlainText("Analyzing image... please wait.")
        self.analyze_btn.setEnabled(False)

        self.worker = ImageWorker(self.image_path, question)
        self.worker.result.connect(self.on_result)
        self.worker.error.connect(self.on_error)
        self.worker.start()

    def on_result(self, text):
        self.output.setPlainText(text)
        self.analyze_btn.setEnabled(True)

    def on_error(self, err):
        self.output.setPlainText(f"Error: {err}")
        self.analyze_btn.setEnabled(True)


# ============================================================
# Main Window
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Offline AI System")
        self.setMinimumSize(860, 620)
        self.setStyleSheet("QMainWindow { background: #181825; }")

        tabs = QTabWidget()
        tabs.setStyleSheet("""
            QTabWidget::pane  { border: 1px solid #45475a; border-radius: 8px; background: #181825; }
            QTabBar::tab      { background: #313244; color: #a6adc8; padding: 8px 20px;
                                border-top-left-radius: 6px; border-top-right-radius: 6px; }
            QTabBar::tab:selected { background: #45475a; color: #cdd6f4; }
        """)

        tabs.addTab(ChatTab(),      "💬  Chat")
        tabs.addTab(SummarizeTab(), "📄  Summarize")
        tabs.addTab(ImageTab(),     "🖼  Image Analysis")

        self.setCentralWidget(tabs)

        # Status bar
        self.status = QStatusBar()
        self.status.setStyleSheet("QStatusBar { background: #1e1e2e; color: #a6adc8; font-size: 9pt; }")
        self.setStatusBar(self.status)
        self.status.showMessage("Checking backend...")

        # Poll backend health on startup
        QTimer.singleShot(1500, self.check_backend)

    def check_backend(self):
        try:
            resp = requests.get(f"{BACKEND_URL}/health", timeout=3)
            data = resp.json()
            models = ", ".join(data.get("models_available", []))
            self.status.showMessage(f"✅  Backend online | Models: {models or 'none pulled yet'}")
        except Exception:
            self.status.showMessage("⚠️  Backend offline — run: python backend.py")


# ============================================================
# Entry point — starts backend automatically then launches UI
# ============================================================
def start_backend():
    """Launch backend.py as a subprocess (runs in background)."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    backend_path = os.path.join(script_dir, "backend.py")
    subprocess.Popen(
        [sys.executable, backend_path],
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    )

if __name__ == "__main__":
    import time
    start_backend()
    time.sleep(2)  # Give the backend a moment to boot

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
