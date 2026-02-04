import os
import io
import re
from flask import Flask, send_file, request, make_response
from flask_cors import CORS
from flask_socketio import SocketIO, emit
from docx import Document
from docx.shared import Pt

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
CORS(app)
socketio = SocketIO(app, cors_allowed_origins="*")

DATA_FILE = 'data.md'

@app.route('/')
def index():
    return send_file('../frontend/index.html')

@app.route('/load', methods=['GET'])
def load_data():
    if not os.path.exists(DATA_FILE):
        return {"content": ""}
    try:
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            content = f.read()
        return {"content": content}
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500

# --- Advanced Download Endpoints ---

def strip_markdown(md):
    text = md
    # Convert <br>\n and <br> to a single newline
    text = text.replace('<br>\n', '\n').replace('<br>', '\n')
    # Headers
    text = re.sub(r'^#+\s+', '', text, flags=re.MULTILINE)
    # Bold/Italic
    text = re.sub(r'(\*\*|__)(.*?)\1', r'\2', text)
    text = re.sub(r'(\*|_)(.*?)\1', r'\2', text)
    # Links/Images
    text = re.sub(r'!\^\[([^\]]*)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    # Lists/Quotes
    text = re.sub(r'^[\-*]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\d+\.\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^>\s+', '', text, flags=re.MULTILINE)
    # Remaining HTML
    text = re.sub(r'<[^>]*>', '', text)
    return text

@app.route('/export/txt', methods=['POST'])
def export_txt():
    content = request.json.get('content', '')
    plain_text = strip_markdown(content)
    
    mem = io.BytesIO()
    mem.write(plain_text.encode('utf-8'))
    mem.seek(0)
    
    return send_file(
        mem,
        as_attachment=True,
        download_name='note.txt',
        mimetype='text/plain'
    )

@app.route('/export/docx', methods=['POST'])
def export_docx():
    content = request.json.get('content', '')
    doc = Document()
    
    # Split content by double newlines to identify paragraphs/blocks
    blocks = re.split(r'\n\s*\n', content)
    
    for block in blocks:
        block = block.strip()
        if not block:
            continue
            
        # Handle Headings
        if block.startswith('#'):
            match = re.match(r'^(#+)\s+(.*)', block)
            if match:
                level = len(match.group(1))
                title = match.group(2)
                doc.add_heading(title, level=min(level, 9))
                continue

        # Handle Lists (simple approach: if block starts with list marker)
        if re.match(r'^[\-*]\s+', block) or re.match(r'^\d+\.\s+', block):
            list_items = re.split(r'\n(?=[\-*]\s+|\d+\.\s+)', block)
            for item in list_items:
                style = 'List Bullet' if re.match(r'^[\-*]\s+', item) else 'List Number'
                text = re.sub(r'^([\-*]|\d+\.)\s+', '', item)
                # Handle <br>\n and <br> inside list item
                text = text.replace('<br>\n', '\n').replace('<br>', '\n')
                p = doc.add_paragraph(style=style)
                process_formatted_text(p, text)
            continue

        # Normal Paragraph
        p = doc.add_paragraph()
        # Convert <br>\n and <br> to a single newline for processing
        text = block.replace('<br>\n', '\n').replace('<br>', '\n')
        process_formatted_text(p, text)

    target = io.BytesIO()
    doc.save(target)
    target.seek(0)
    
    return send_file(
        target,
        as_attachment=True,
        download_name='note.docx',
        mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    )

def process_formatted_text(paragraph, text):
    """Handles basic bold formatting and soft line breaks within a paragraph."""
    # Split by bold markers
    parts = re.split(r'(\*\*.*?\*\*)', text)
    for part in parts:
        if part.startswith('**') and part.endswith('**'):
            run_text = part[2:-2]
            add_text_with_breaks(paragraph, run_text, bold=True)
        else:
            add_text_with_breaks(paragraph, part, bold=False)

def add_text_with_breaks(paragraph, text, bold=False):
    """Adds text to a paragraph, converting \n to soft line breaks."""
    lines = text.split('\n')
    for i, line in enumerate(lines):
        if line:
            run = paragraph.add_run(line)
            if bold:
                run.bold = True
        if i < len(lines) - 1:
            paragraph.add_run().add_break() # This is the soft return

# --- Real-time Events ---

@socketio.on('connect')
def handle_connect():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            content = f.read()
        emit('update_text', {'content': content})

@socketio.on('text_change')
def handle_text_change(data):
    content = data.get('content', '')
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        f.write(content)
    emit('update_text', {'content': content}, broadcast=True, include_self=False)

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)