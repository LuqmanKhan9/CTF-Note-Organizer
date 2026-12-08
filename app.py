import streamlit as st
import sqlite3
import json
import os
from datetime import datetime
from google import genai
from google.genai import types
import numpy as np

# ---------- Page Config ----------
st.set_page_config(page_title="CTF Note Organizer", page_icon="🔐", layout="wide")

DB_PATH = "ctf_notes.db"
EMBED_MODEL = "gemini-embedding-001"
GEN_MODEL = "gemini-3.5-flash-lite"

# ---------- Gemini Client ----------
def get_gemini_client():
    api_key = st.secrets.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        st.error("GEMINI_API_KEY not found. Add it to `.streamlit/secrets.toml` or set as environment variable.")
        return None
    return genai.Client(api_key=api_key)

# ---------- Database ----------
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target TEXT NOT NULL,
                phase TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                description TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()

def add_note(target, phase, title, content, embedding_vec=None):
    emb_json = json.dumps(embedding_vec) if embedding_vec else None
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO notes (target, phase, title, content, embedding) VALUES (?, ?, ?, ?, ?)",
            (target, phase, title, content, emb_json)
        )
        conn.commit()
        return conn.execute("SELECT last_insert_rowid()").fetchone()[0]

def get_notes(target=None, phase=None):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        query = "SELECT id, target, phase, title, content, created_at FROM notes WHERE 1=1"
        params = []
        if target:
            query += " AND target = ?"
            params.append(target)
        if phase:
            query += " AND phase = ?"
            params.append(phase)
        query += " ORDER BY created_at DESC"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

def get_all_targets():
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT name FROM targets ORDER BY name").fetchall()
        return [r[0] for r in rows]

def add_target(name, description=""):
    with sqlite3.connect(DB_PATH) as conn:
        try:
            conn.execute("INSERT INTO targets (name, description) VALUES (?, ?)", (name, description))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

def get_notes_with_embeddings(target=None):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        query = "SELECT id, target, phase, title, content, embedding FROM notes WHERE embedding IS NOT NULL"
        params = []
        if target:
            query += " AND target = ?"
            params.append(target)
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

def delete_note(note_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.commit()

def delete_target(target_name):
    with sqlite3.connect(DB_PATH) as conn:
        # Delete all notes associated with the target first
        conn.execute("DELETE FROM notes WHERE target = ?", (target_name,))
        # Then delete the target itself
        conn.execute("DELETE FROM targets WHERE name = ?", (target_name,))
        conn.commit()

# ---------- Gemini Functions ----------
def generate_embedding(client, text):
    try:
        result = client.models.embed_content(
            model=EMBED_MODEL,
            contents=text,
        )
        return result.embeddings[0].values
    except Exception as e:
        st.warning(f"Embedding failed: {e}")
        return None

def semantic_search(client, query, target=None, top_k=5):
    query_vec = generate_embedding(client, query)
    if query_vec is None:
        return []
    
    notes = get_notes_with_embeddings(target)
    if not notes:
        return []
    
    query_vec = np.array(query_vec)
    scored = []
    for note in notes:
        try:
            note_vec = np.array(json.loads(note["embedding"]))
            similarity = np.dot(query_vec, note_vec) / (np.linalg.norm(query_vec) * np.linalg.norm(note_vec) + 1e-10)
            scored.append((similarity, note))
        except:
            continue
    
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:top_k]

def generate_report(client, target):
    notes = get_notes(target=target)
    if not notes:
        return None
    
    notes_text = "\n\n---\n\n".join([
        f"[Phase: {n['phase']}] {n['title']}\n{n['content']}"
        for n in notes
    ])
    
    prompt = f"""You are a professional penetration tester writing a final report for target: {target}

Below are all my raw notes organized by phase. Generate a clean, professional pentest report in Markdown format with the following sections:
1. Executive Summary
2. Scope & Target Information
3. Methodology & Tools Used
4. Findings (organized by phase: Recon, Scanning, Enumeration, Exploitation, Post-Exploitation)
5. Remediation Recommendations
6. Appendix (raw notes reference)

Raw Notes:
{notes_text}

Report:"""
    
    try:
        response = client.models.generate_content(
            model=GEN_MODEL,
            contents=prompt,
        )
        return response.text
    except Exception as e:
        st.error(f"Report generation failed: {e}")
        return None

# ---------- UI ----------
st.title("🔐 CTF & Pentest Note Organizer")
st.caption("Organize scan outputs, exploit notes, and generate professional reports with Gemini.")

init_db()
client = get_gemini_client()

# Sidebar
with st.sidebar:
    st.header("🎯 Targets")
    targets = get_all_targets()
    
    with st.expander("➕ Add New Target"):
        new_target = st.text_input("Target Name (e.g., HTB-Machine-01)", key="new_target_input")
        target_desc = st.text_area("Description (optional)", key="new_target_desc")
        if st.button("Create Target"):
            if new_target.strip():
                if add_target(new_target.strip(), target_desc):
                    st.success(f"Target '{new_target}' created!")
                    st.rerun()
                else:
                    st.warning("Target already exists.")
            else:
                st.warning("Enter a target name.")
    
    st.divider()
    selected_target = st.selectbox("Active Target", ["All"] + targets if targets else ["No targets yet"])

    # Danger Zone: Delete Target
    if targets and selected_target != "All" and selected_target != "No targets yet":
        st.divider()
        st.subheader("⚠️ Danger Zone")
        if st.button(f"🗑️ Delete Target: {selected_target}"):
            delete_target(selected_target)
            st.success(f"Target '{selected_target}' and its notes deleted!")
            st.rerun()

# Main tabs
tab1, tab2, tab3, tab4 = st.tabs(["📝 Add Note", "🔍 Semantic Search", "📋 Browse Notes", "📄 Generate Report"])

# Tab 1: Add Note
with tab1:
    st.subheader("Add a Note")
    
    if not targets:
        st.info("Create a target in the sidebar first.")
    else:
        with st.form("add_note_form"):
            col1, col2 = st.columns(2)
            with col1:
                note_target = st.selectbox("Target", targets, key="note_target")
                phase = st.selectbox("Phase", ["Recon", "Scanning", "Enumeration", "Exploitation", "Post-Exploitation", "Other"])
            with col2:
                title = st.text_input("Note Title (e.g., 'Nmap Full Port Scan')")
            
            content = st.text_area("Content (paste Nmap output, Burp notes, exploit code, etc.)", height=250)
            
            submitted = st.form_submit_button("Save Note with Embedding")
            if submitted:
                if title.strip() and content.strip():
                    with st.spinner("Generating embedding..."):
                        emb = generate_embedding(client, f"{title}\n{content}") if client else None
                    note_id = add_note(note_target, phase, title.strip(), content.strip(), emb)
                    if emb:
                        st.success(f"Note #{note_id} saved with semantic embedding!")
                    else:
                        st.warning(f"Note #{note_id} saved without embedding (search will be limited).")
                    st.rerun()
                else:
                    st.warning("Title and content are required.")

# Tab 2: Semantic Search
with tab2:
    st.subheader("Semantic Search Across Notes")
    st.caption("Find connections between enumeration phases, even when keywords don't match exactly.")
    
    if not client:
        st.warning("Gemini client not initialized. Check your API key.")
    else:
        search_query = st.text_input("What are you looking for?", placeholder="e.g., 'open ports related to web services' or 'credentials found in config files'")
        col1, col2 = st.columns([1, 3])
        with col1:
            top_k = st.number_input("Results", min_value=1, max_value=20, value=5)
        
        if st.button("Search") and search_query.strip():
            search_target = None if selected_target == "All" else selected_target
            with st.spinner("Searching semantically..."):
                results = semantic_search(client, search_query, search_target, top_k)
            
            if results:
                for score, note in results:
                    with st.expander(f"**{note['title']}** — {note['phase']} @ {note['target']} (relevance: {score:.3f})"):
                        st.text(note["content"][:2000])
            else:
                st.info("No results. Make sure you've added notes with embeddings.")

# Tab 3: Browse Notes
with tab3:
    st.subheader("Browse & Delete Notes")
    
    browse_target = None if selected_target == "All" else selected_target
    notes = get_notes(target=browse_target)
    
    if notes:
        for note in notes:
            # Use columns to put the note on the left and the delete button on the right
            col1, col2 = st.columns([8, 1])
            
            with col1:
                with st.expander(f"[{note['phase']}] {note['title']} — {note['target']} ({note['created_at'][:10]})"):
                    st.text(note["content"])
            
            with col2:
                # Streamlit requires a unique key for every button in a loop
                if st.button("🗑️", key=f"del_{note['id']}", help="Delete this note"):
                    delete_note(note["id"])
                    st.success("Note deleted!")
                    st.rerun()
    else:
        st.info("No notes found. Add some in the 'Add Note' tab.")

# Tab 4: Generate Report
with tab4:
    st.subheader("Generate Pentest Report")
    st.caption("Compile all notes for a target into a clean, professional report.")
    
    if not client:
        st.warning("Gemini client not initialized.")
    elif not targets:
        st.info("Create a target and add notes first.")
    else:
        report_target = st.selectbox("Select target for report", targets, key="report_target")
        
        if st.button("Generate Report", type="primary"):
            with st.spinner("Gemini is writing your report..."):
                report = generate_report(client, report_target)
            
            if report:
                st.markdown("---")
                st.markdown(report)
                st.download_button(
                    "Download Report as Markdown",
                    report,
                    file_name=f"{report_target}_pentest_report.md",
                    mime="text/markdown"
                )
            else:
                st.error("Report generation failed. Ensure notes exist for this target and your API key is valid.")
