# 🔐 CTF & Pentest Note Organizer

A Streamlit app for ethical hackers and CTF players to organize scan outputs, exploit notes, and write-ups — then query them semantically and generate clean final reports using Google Gemini.

## Features

- **Target-based organization** — Group all notes (Nmap scans, Burp notes, exploit code) by machine or target
- **Phase tagging** — Categorize notes as Recon, Scanning, Enumeration, Exploitation, Post-Exploitation, or Other
- **Semantic search** — Use Gemini embeddings to find connections across phases, even when exact keywords don't match
- **AI report generation** — Compile raw notes into a professional Markdown pentest report with one click
- **Local SQLite storage** — All data stays on your machine (no cloud database)

## Quick Start

### 1. Clone and install

```bash
git clone <your-repo-url>
cd ctf-note-organizer
pip install -r requirements.txt
