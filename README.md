# ATS Resume Scorer

A web app that scores how well a resume matches a job description and returns actionable feedback. Built with FastAPI + Streamlit, using spaCy and Sentence Transformers for NLP and the Groq API for LLM-generated suggestions.

## What it does

1. Upload a resume (PDF / DOC / DOCX) and paste a job description.
2. The backend parses the resume, extracts skills and experience, and compares them to the JD using semantic similarity.
3. You get an ATS score, a breakdown by category (formatting, keywords, content, skill validation, ATS compatibility), and LLM-written suggestions for what to improve.
4. Past analyses are saved to your account so you can revisit them.

## Tech stack

- **Frontend:** Streamlit
- **Backend:** FastAPI (Python)
- **NLP:** spaCy (`en_core_web_md`), Sentence Transformers (`all-MiniLM-L6-v2`)
- **LLM:** Groq API (Llama 3)
- **Auth + Database:** Supabase (email/password and Google OAuth)
- **PDF report export:** WeasyPrint + Jinja2

## Project structure

```text
ATS_Resume_scorer/
├── backend/              FastAPI app, NLP services, API routes
├── frontend/             Streamlit app, views, components
├── jupyter notebook/     Research and dataset preparation
├── datasets/             Processed data and resume embeddings
├── dataset.xlsx          Original resume and job description dataset
├── requirements.txt      Combined backend + frontend dependencies
└── .gitignore            Files excluded from source control
```

## Setup

### 1. Clone and create a virtual environment

```bash
git clone https://github.com/Kushagra2418/ATS_Resume_scorer.git
cd ATS_Resume_scorer
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
python -m spacy download en_core_web_md
```

WeasyPrint needs system libraries on Linux:

```bash
# Fedora
sudo dnf install -y cairo pango gdk-pixbuf2 libffi

# Debian / Ubuntu
sudo apt install -y libcairo2 libpango-1.0-0 libpangoft2-1.0-0 libffi-dev
```

On Windows, if WeasyPrint's Cairo/Pango libraries are unavailable, PDF export
uses the ReportLab fallback.

### 3. Configure environment variables

Create a `.env` file in the project root with:

```text
SUPABASE_URL=your_supabase_url
SUPABASE_KEY=your_supabase_service_role_key
SUPABASE_ANON_KEY=your_supabase_anon_key
GROQ_API_KEY=your_groq_api_key
```

The Streamlit frontend also requires Supabase configuration. Add the following
values to `frontend/.streamlit/secrets.toml`:

```toml
SUPABASE_URL = "your_supabase_url"
SUPABASE_ANON_KEY = "your_supabase_anon_key"
```

You need:

- A **Supabase** project for authentication and saved analyses.
- A **Groq** API key for LLM-generated suggestions.
- (Optional) Google OAuth configured in Supabase for Google sign-in.

### 4. Run the backend

From the project root:

```bash
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

The API is available at `http://localhost:8000`.

### 5. Run the frontend

In a new terminal, activate the virtual environment and run:

```bash
streamlit run frontend/streamlit_app.py
```

The app opens at `http://localhost:8501`.

### Run with Docker Compose

1. Copy `.env.example` to `.env` and fill in your Supabase credentials (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_KEY`, and optionally `SUPABASE_JWT_SECRET`, `GROQ_API_KEY`, `GROQ_MODEL`).
2. Keep `AUTH_REDIRECT_URL=http://localhost:8502` matching the Docker frontend port (and add `http://localhost:8502` to **Authentication → URL Configuration → Redirect URLs** in Supabase).
3. Build and start both services:

```bash
docker compose up --build -d
```

The frontend opens at `http://localhost:8502` and the backend API at `http://localhost:8000/docs` (inside Compose, the frontend reaches the backend at `http://backend:8000`).

> **Note:** Google sign-in is only shown when the Google provider is enabled in your Supabase project (**Authentication → Providers → Google**).

## Notes

- Never commit `.env` or `secrets.toml`; they contain API keys.
- The first run downloads the Sentence Transformer model and caches it locally.
- Scoring still works without a Groq key; only LLM-generated suggestions require it.
- The Jupyter notebooks are for research and dataset preparation and are not required to run the app.
