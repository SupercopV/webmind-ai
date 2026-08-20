# WebMind AI - Website Research Assistant

WebMind AI is a production-grade website research and questioning assistant. It allows users to ingest public documentation or websites, locally crawl same-domain sublinks, compute embeddings, store them in a local vector database, and perform semantic queries using an agentic LangGraph workflow grounded by the Groq LLM API.

The project is built specifically to address Render Free Tier memory and CPU constraints by hosting all embedding caching and vector indexing algorithms locally without paid vendor platforms (like Pinecone or OpenAI), maintaining a 100% cost-safe deployment profile suitable for recruiters.

---

## Key Features

1. **Intelligent Crawling & Scraping**:
   - Limit of 5 pages maximum parsed in same-domain namespaces to prevent memory overloads.
   - Robust SSRF guards to block queries resolving private networks (localhost, Docker subnet ranges, AWS metadata instances, private class blocks).
   
2. **Local Vector Search System**:
   - WebMind AI uses a lightweight TF-IDF vectorization pipeline for memory-efficient deployment on free-tier infrastructure while retaining FAISS-based semantic-style retrieval and the full LangGraph + Groq RAG workflow.
   - Generates and writes L2-normalized TF-IDF vector coordinates and stores them in FAISS inner product indexes (`IndexFlatIP`) cached on local disk spaces.

3. **LangGraph Agent Workflow**:
   - Structured 4-stage StateGraph flow:
     1. **Analyze Question**: Groq intent classifier categorizes if a query requires semantic research or conversational response routing.
     2. **Decide Routing**: Conditional edge navigation checks intent and branches dynamically.
     3. **YES (Lookup)**: Invokes semantic FAISS vector search, binds matching paragraphs and returns clickable source references.
     4. **Grounded Answer**: Feeds context to Groq model to draft responses strictly bounded to facts (zero hallucination).

4. **Try Demo Recruiter Mode**:
   - Real, instant search on Python virtual environments. Avoids cold-crawling delays by fetching pre-seeded documentation instantly. Contains real FAISS search and agent outputs rather than faked strings.

5. **AI Pipeline Visualizer**:
   - Visual dashboard status layout that highlights system steps (Ingestion, Embedding, FAISS Lookup, LangGraph Routing, Groq Generation) in real-time as the query runs.

---

## Technology Stack

- **Backend**: Python 3, Django, Django Rest Framework (CORS enabled, DRF AnonRate throttling enabled)
- **Vector Core**: FAISS, `scikit-learn` (TF-IDF Vectorizer), LangChain, LangGraph
- **AI Backend**: ChatGroq (Llama-3.1-8b-instant)
- **Frontend**: React 19 (Vite), Tailwind CSS v3, Axios, Lucide React icons

---

## Installation & Local Execution

### Backend Setup

1. Navigate to the backend directory:
   ```bash
   cd backend
   ```

2. Create a virtual environment and activate it:
   ```bash
   python -m venv venv
   # On Windows:
   .\venv\Scripts\activate
   # On UNIX:
   source venv/bin/activate
   ```

3. Install required packages:
   ```bash
   pip install -r requirements.txt
   ```

4. Create a `.env` file based on `.env.example` and insert your API keys:
   ```bash
   cp .env.example .env
   ```
   *Make sure `GROQ_API_KEY` contains your active key.*

5. Run migrations:
   ```bash
   python manage.py migrate
   ```

6. Run the local backend test suite (15 unit tests covering routing, crawlers, TF-IDF vectorization, FAISS Inner Product indexing, and error handling views):
   ```bash
   python backend/manage.py test api
   ```

7. Run the development server:
   ```bash
   python manage.py runserver
   ```

---

### Frontend Setup

1. Navigate to the frontend directory:
   ```bash
   cd frontend
   ```

2. Install dependencies:
   ```bash
   npm install --no-audit --no-fund
   ```

3. Run the development bundler:
   ```bash
   npm run dev
   ```

4. Build and minify for production:
   ```bash
   npm run build
   ```

---

## Production Deployments

- **Backend (Render)**: Set env variables (`GROQ_API_KEY`, `DJANGO_SECRET_KEY`) under the Render Web Service configuration linked in `render.yaml`.
- **Frontend (Vercel)**: Point build output in `vercel.json`. Set environment variables: `VITE_API_URL` linking your Render backend domain suffix.
