# WebMind AI — AI Website Research Assistant

WebMind AI is a production-ready, local-first website research and questioning assistant. It addresses the challenge of consuming large volumes of online documentation or web content by allowing users to ingest a target URL, automatically discover and crawl same-domain subpages, extract clean textual content, construct a local vector database, and perform grounded, citation-backed semantic queries through an agentic workflow. 

By utilizing a highly optimized, light-weight local CPU retrieval engine alongside remote Large Language Model generation, WebMind AI runs efficiently on restricted cloud environments (such as Render's 512 MB RAM Free Tier) without crashing, precluding the need for costly external vector databases or high-overhead machine learning infrastructures.

---

## Overview

### Purpose
When researching complex systems, codebase documentations, or long-form documentation pages, manually opening tabs and searching text is time-consuming and prone to informational silos. WebMind AI builds an instantaneous, isolated search indexing service for any specified website. 

### Core Capabilities
* **Automatic Web Ingestion**: Users supply a single website URL. The system validates the domain, performs safety checks, and crawls public internal pages.
* **Grounded Answer Engine**: When a user queries their research base, WebMind AI runs semantic keyword matching to retrieve the exact source paragraphs, supplying them directly to the LLM.
* **Zero-Hallucination Bandwidth**: The AI assistant is strictly instructed to constrain its answers to the crawled facts, citing sources with names and links, and explicitly reporting if the answer cannot be found in the ingested material.
* **Cost-Efficient Local Vector Indexing**: Computes text vector coordinates and runs matching searches on the local server local-disk storage using TF-IDF and Facebook AI Similarity Search (FAISS).

---

## Key Features

1. **Intelligent crawling & Scraping**:
   - Limit-bounded, single-domain web scraping (max 5 pages) protects system bandwidth and limits scraping loops.
   - Robust SSRF (Server-Side Request Forgery) protection prevents crawling internal network namespaces, private subnets, localhost ports, metadata service APIs, and reserved address ranges.
2. **Local Vector Search**:
   - Generates document embeddings using a memory-efficient L2-normalized TF-IDF vectorization mechanism.
   - Stores dense feature descriptors inside a FAISS Inner Product Flat index (`faiss.IndexFlatIP`) to calculate cosine similarity statistics without heavy PyTorch ML dependencies.
   - Persists fitted vectorizers (`tfidf.pkl`) and indexes (`index.faiss`) using session-based filesystem directories.
3. **LangGraph Agent Workflow**:
   - Utilizes a structured 4-state workflow graph:
     - **Analyze Question**: Groq intent classifier categorizes if a query requires semantic research or a conversational response.
     - **Decide Routing**: Dynamic conditional router directs query traffic context.
     - **Semantic Lookup**: FAISS vector store matches and returns relevant text paragraphs and URI citations.
     - **Grounded Answer**: Generates fact-bound outputs utilizing matching paragraphs.
4. **Try Demo Recruiter Mode**:
   - Provides a pre-seeded indexing showcase compiled from system documentation, allowing immediate review of the RAG pipeline without waiting for cold crawling.
5. **Interactive UI Analytics Dashboard**:
   - Shows detailed pipeline visualizers tracking progress stages (Web Crawling, Embedding, FAISS Lookup, LangGraph Routing, Groq Generation) in real-time.
   - Restricts client-side polling loops upon hitting terminal states and alerts to exact backend error details.

---

## How It Works

```text
User enters website URL
        ↓
Backend receives analysis request
        ↓
Website crawler fetches relevant pages (SSRF verified)
        ↓
Web content is extracted and cleaned (BeautifulSoup4)
        ↓
Content is divided into 1000-character chunks with 200-character overlap
        ↓
TF-IDF vectors are generated (scikit-learn)
        ↓
Vectors are indexed using FAISS Inner Product Flat Index (.faiss)
        ↓
User asks a question
        ↓
LangGraph agent determines the appropriate route (YES: Search / NO: Conversational)
        ↓
Relevant chunks are retrieved from FAISS (top k=4)
        ↓
Retrieved context is provided to the Groq LLM (llama-3.1-8b-instant)
        ↓
LLM generates a grounded answer
        ↓
Answer + relevant sources are returned to the React UI
```

1. **Ingestion & Extraction**: The crawler validates the target domain name, issues standard requests to pull raw HTML documents, splits them into semantic paragraphs, and excludes administrative blocks, menus, or footer links.
2. **Vector Space Mapping**: Clean text is segmented into fixed-size chunks. The script fits a TF-IDF vectorizer over the site vocabulary, computes TF-IDF coordinates, normalizes them using L2-regularization, and registers them in a FAISS inner product database which mimics cosine distance metrics on CPU hardware.
3. **Routing Decision**: The user query is evaluated by an LLM-based classifier. If it is conversational (e.g., "Hello!"), the agent bypasses the retrieval logic to respond directly. If it is factual, it navigates to the lookup state.
4. **Retrieval & Context Insertion**: The question is converted into a vector, and the closest four text chunks are selected. These chunks are appended as context inside the grounding prompt sent to the LLM.
5. **Attribution Output**: The engine responds with markdown formatting, returning the exact document titles and source link paths to the client layout.

---

## System Architecture

The application is structured into decoupled core layers:

```text
┌─────────────────────────────────────────────────────────┐
│                    React Frontend                       │
│  (UX Dashboard, Pipeline Visualizer, Chat Interface)    │
└────────────────────────────┬────────────────────────────┘
                             │  HTTP requests / JSON
                             ▼
┌─────────────────────────────────────────────────────────┐
│                 Django REST Backend                     │
│  (views.py Endpoints, Serialization, Thread Workers)    │
└────────────────────────────┬────────────────────────────┘
                             │  Internal Modules
                             ▼
┌─────────────────────────────────────────────────────────┐
│            Crawling & Vector Processing                 │
│  (crawler.py SSRF-safe crawls, storage.py Core)         │
└────────────┬───────────────────────────────┬────────────┘
             │                               │
             ▼                               ▼
┌──────────────────────────┐   ┌──────────────────────────┐
│   scikit-learn TF-IDF    │   │      FAISS Engine        │
│    (Feature Vectors)     │   │   (IndexFlatIP Search)   │
└──────────────────────────┘   └──────────────────────────┘
             │                               │
             └───────────────┬───────────────┘
                             │  Context Extraction
                             ▼
┌─────────────────────────────────────────────────────────┐
│                  LangGraph StateGraph                   │
│   (analyze_question → search_knowledge_base → answer)   │
└────────────────────────────┬────────────────────────────┘
                             │  JSON Prompt / HTTP
                             ▼
┌─────────────────────────────────────────────────────────┐
│                       Groq LLM                          │
│               (llama-3.1-8b-instant)                    │
└─────────────────────────────────────────────────────────┘
```

* **React Frontend**: A clean single-page presentation view. It communicates asynchronously with the backend API, maintaining polling states, checking active task milestones, rendering pipeline execution loops, and storing conversation trees.
* **Django REST Backend**: Directs service orchestration, manages database tables (Analysis, Source, ChatMessage), schedules isolated threading loops for non-blocking scraping operations, and serves endpoint response structures.
* **Embedding/Retrieval Layer**: Combines scikit-learn feature modeling functions with FAISS matrix libraries, storing vectorized outputs locally in folder directories matching UUID IDs.
* **LangGraph Agent**: Binds LLM actions and lookup tasks in a cyclic state chart. Captures state contexts (questions, search determinations, chunks, response outputs) and updates progress lists.
* **Groq LLM**: A high-speed inference cloud hosting service configured to invoke `llama-3.1-8b-instant` for routing classifications and final response formulations.

---

## AI / RAG Pipeline

Standard LLMs suffer from temporal knowledge ceilings and context hallucinations. WebMind AI implements a **Retrieval-Augmented Generation (RAG)** pipeline to supply factual knowledge:

1. **Website Ingestion**: Crawls safe same-domain web destinations.
2. **Text Extraction**: Strips HTML tags, styles, and Javascript elements.
3. **Chunking**: Uses 1000-sized windows with 200-overlapping margins to preserve context crossing chunks.
4. **Vectorizing**: Fits and transforms the vocabulary metrics using TF-IDF.
5. **Storing**: Saves raw chunks on disk and creates FAISS indexing matrices.
6. **Query Processing**: Calculates vector coordinates for incoming user prompts.
7. **Semantic Search**: Scores index cosine similarities, retrieving the top 4 matches.
8. **Routing**: Analyzes if search is required or if it is conversational.
9. **Grounding Prompt Injection**: Binds text chunks to a strict fact-bound prompt.
10. **Inference**: Groq processes inputs and provides response outputs.
11. **Attribution**: Pairs responses with source details for audit confirmation.

---

## LangGraph Agent

LangGraph coordinates state flows using nodes and conditional lines:

```mermaid
graph TD
    Entry([Start]) --> Node1[analyze_question]
    Node1 --> Router{Decide Routing}
    Router -- Factual query (YES) --> Node2[search_knowledge_base]
    Router -- Chat conversational (NO) --> Node3[generate_answer]
    Node2 --> Node3
    Node3 --> Exit([End])
```

* **Node 1 (`analyze_question`)**: Issues a zero-temperature classification prompt to Groq to inspect query intent. Returns `need_search` boolean.
* **Conditional Routing Line (`router`)**: If `need_search` is True, it routes execution to `search_knowledge_base`. Otherwise, it routes directly to `generate_answer`.
* **Node 2 (`search_knowledge_base`)**: Imports index vectors, runs FAISS search lookup, normalizes content, and formats markdown paragraphs.
* **Node 3 (`generate_answer`)**: Injects retrieved context paragraphs (if any) and processes the target grounding rules to formulate response outputs.

---

## Technology Stack

| Category | Technology | Purpose |
|---|---|---|
| **Frontend Framework** | React 19 (Vite) | Main client dashboard interface |
| **Styling** | Tailwind CSS v3 | User interface design, components, and layout styling |
| **HTTP Client** | Axios | Frontend connection queries to backend REST APIs |
| **Backend Core** | Python 3.12.10, Django 4.2+ | Server structure, worker threading, and database setup |
| **API Management** | Django REST Framework | Endpoint controls, serialization, and traffic throttling |
| **Database** | SQLite3 | Relational database (tracks Analysis, Source pages, Chat logs) |
| **Scraping Utilities** | BeautifulSoup4, Requests | Safe domain connection web parsers |
| **Vector Engine** | FAISS (`faiss-cpu` 1.7.4) | Dense vector storage and similarity searches |
| **Embedding Engine** | `scikit-learn` (TF-IDF Vectorizer) | Text vector mapping without GPU/PyTorch RAM footprints |
| **Orchestration** | LangGraph | StateGraph workflow and agent routing rules |
| **AI Integration**| ChatGroq (`langchain-groq`) | LLM client connector |
| **Primary LLM** | `llama-3.1-8b-instant` | Language model for classifications and grounded generations |

---

## Frontend

The frontend interface comprises a dashboard with three main panels:
1. **Research Hub**: Holds URL ingestion inputs, SSRF validation indicators, and trigger buttons for analysis jobs.
2. **Analysis Progress Tracker**: Displays visual checkmarks and active status bars (Crawler, Chunking, Indexing) detailing backend progress.
3. **Chat Room Dashboard**:
   - **Chat pane**: Handles inputs and prints replies in markdown.
   - **Pipeline trace visualizer**: Traces active agent steps (Routing, FAISS Search, LLM Generation) in real-time.
   - **Reference side-bar**: Lists links and page sources used to generate responses.

---

## Backend

The Django backend provides non-blocking endpoints, initiating crawling routines asynchronously on light background threads.

### API Flow
The REST API endpoints implemented are:

* **`GET /api/health/`**
  - **Purpose**: Server status audit checks.
  - **Response**: `{"status": "ok"}` *(HTTP 200)*
* **`POST /api/analyze/`**
  - **Purpose**: Triggers ingestion crawling on target URL.
  - **Request Body**: `{"url": "https://example.com"}`
  - **Response**: Ingestion status details *(HTTP 202)*
* **`GET /api/analyze/<uuid:id>/`**
  - **Purpose**: Polls ingestion progress, status indicators, and error logs.
  - **Response**: Analysis serialize payload *(HTTP 200)*
* **`GET /api/sources/<uuid:id>/`**
  - **Purpose**: Lists all safety-crawled page titles and URLs.
  - **Response**: Source list records *(HTTP 200)*
* **`POST /api/chat/`**
  - **Purpose**: Runs basic RAG direct retrieval and Groq chat execution.
  - **Request Body**: `{"analysis_id": "<uuid>", "question": "..."}`
  - **Response**: Markdown answer + sources *(HTTP 200 / error code)*
* **`POST /api/agent/chat/`**
  - **Purpose**: Processes LangGraph workflow routing and response creation.
  - **Request Body**: `{"analysis_id": "<uuid>", "question": "..."}`
  - **Response**: Answer + source citations + agent activity paths *(HTTP 200 / error code)*

---

## Data and Retrieval

During indexing:
- Web pages are extracted and mapped to `Source` model instances.
- Combined text elements are divided into 1000-character segments (with 200-overlapping tokens).
- A site-specific TF-IDF model evaluates text chunks, normalizes vector outputs, and compiles them in a localized `index.faiss` flat array.
- Retrieval triggers a matrix dot product calculation against query coordinates, retrieving the 4 closest document excerpts for LLM grounding.

---

## Example Use Case

1. **Ingest Target**: User enters `https://docs.python.org/3/` in the Research Hub.
2. **Analysis Progress**: WebMind AI analyzes boundaries, crawls 5 internal pages, segments content into 40 blocks, builds TF-IDF arrays, and saves FAISS files.
3. **Ask Question**: User types `"What is a Python virtual environment?"` in the chat input.
4. **Agent Route**: LangGraph router node classifies question as search-critical.
5. **Retrieval**: System matches chunk 12 (detailing virtual env commands) and retrieves it.
6. **LLM Generation**: Groq output returns:
   > A Python virtual environment is an isolated directory that contains its own Python installation and additional library packages, preventing conflict with global software versions. You can configure one using `python3 -m venv <directory>`.
7. **Citations Display**: Left-side Reference panel updates with direct clickable links pointing to page source URL locations.

---

## Example Applications

- **Developer API Research**: Quick ingestion of framework updates or developer documentation pages to query features.
- **Product Manual Q&A**: Researching product guidelines, user handbooks, or service terms.
- **Academic Citation Retrieval**: Indexing research archives and generating summaries grounded by specific citations.
- **Internal Knowledge Automation**: Querying company manuals or wiki documents without high infrastructure costs.

---

## Error Handling

* **Missing / Placeholder API Key**: Rejects local configurations containing default placeholder values (`gsk_your_groq_api_key_goes_here`) and returns `Groq API key is not configured.` *(HTTP 503)*.
* **Authentication Failures**: Handles unauthorized server responses and displays `Groq authentication failed. Check GROQ_API_KEY.` *(HTTP 401)*.
* **Throttling & Rate Limits**: Captures Groq API rate limits and advises `Groq rate limit reached. Please try again later.` *(HTTP 429)*.
* **Model Configuration Errors**: Rejects unavailable models or bad format inputs, advising `Groq generation failed. Check the backend logs.` *(HTTP 400)*.

---

## Project Structure

```text
WebMind-AI/
├── backend/
│   ├── .env.example
│   ├── .python-version
│   ├── manage.py
│   ├── requirements.txt
│   ├── api/
│   │   ├── migrations/
│   │   ├── __init__.py
│   │   ├── apps.py
│   │   ├── crawler.py          # Crawler logic & SSRF safety rules
│   │   ├── models.py           # Analysis database schemas
│   │   ├── serializers.py      # Serializers for progress metrics
│   │   ├── storage.py          # TF-IDF & FAISS core index service
│   │   ├── tests.py            # Unit tests for APIs & Groq scenarios
│   │   ├── urls.py             # Route URL registries
│   │   ├── views.py            # Chat and ingestion endpoints
│   │   └── workflow.py         # StateGraph agent routing rules
│   └── webmind/
│       ├── __init__.py
│       ├── settings.py
│       ├── urls.py
│       ├── wsgi.py
│       └── asgi.py
├── frontend/
│   ├── package.json
│   ├── vite.config.js
│   ├── tailwind.config.js
│   ├── index.html
│   └── src/
│       ├── main.jsx
│       ├── index.css
│       ├── App.jsx             # React app and polling loops
│       ├── components/
│       └── pages/
├── render.yaml                 # Render cloud blueprint settings
└── README.md                   # Project documentation
```
