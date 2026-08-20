import os
import json
import shutil
import logging
from django.conf import settings

# Setup simple logger
logger = logging.getLogger(__name__)

# Track loaded model to prevent duplicate loading
_embedding_model = None

def get_embedding_model():
    """
    Lazy loader for SentenceTransformer. 
    Keeps it cached in-memory and prints/logs system diagnostics.
    """
    global _embedding_model
    if _embedding_model is None:
        import time
        logger.info("Initializing SentenceTransformer 'all-MiniLM-L6-v2'...")
        start_time = time.time()
        
        # Load local transformers library
        from sentence_transformers import SentenceTransformer
        _embedding_model = SentenceTransformer('all-MiniLM-L6-v2', device='cpu')
        
        duration = time.time() - start_time
        logger.info(f"Embedding model loaded successfully in {duration:.2f} seconds.")
    return _embedding_model

def chunk_text(text, chunk_size=300, overlap=50):
    """
    Split text into words blocks with overlap.
    """
    words = text.split()
    chunks = []
    
    if len(words) <= chunk_size:
        return [" ".join(words)]
        
    i = 0
    while i < len(words):
        chunk_words = words[i:i + chunk_size]
        chunk_str = " ".join(chunk_words)
        if chunk_str.strip():
            chunks.append(chunk_str)
        if i + chunk_size >= len(words):
            break
        i += chunk_size - overlap
        
    return chunks

class FAISSVectorStore:
    @staticmethod
    def _get_analysis_dir(analysis_id):
        # Convert UUID to str
        return os.path.join(settings.FAISS_STORAGE_DIR, str(analysis_id))

    @classmethod
    def save_index(cls, analysis_id, pages):
        """
        Chunks pages, embeds, creates index, and saves to file.
        pages list is like: [{'url': ..., 'title': ..., 'text': ...}]
        """
        import faiss
        import numpy as np
        
        analysis_dir = cls._get_analysis_dir(analysis_id)
        os.makedirs(analysis_dir, exist_ok=True)
        
        # 1. Chunk documents
        chunks_metadata = []
        texts_to_embed = []
        
        for page in pages:
            raw_text = page['text']
            page_chunks = chunk_text(raw_text)
            
            for index, chunk in enumerate(page_chunks):
                chunks_metadata.append({
                    'chunk_index': index,
                    'source_url': page['url'],
                    'title': page['title'],
                    'text': chunk
                })
                texts_to_embed.append(chunk)
                
        if not texts_to_embed:
            raise ValueError("No read content found to index.")
            
        logger.info(f"save_index: Chunking documents complete. Extracted {len(texts_to_embed)} semantic context units/chunks total.")
            
        # 2. Embed content
        import time
        model = get_embedding_model()
        logger.info(f"save_index: Executing SentenceTransformer embedding computation via CPU for {len(texts_to_embed)} chunks...")
        start_embed_time = time.time()
        # encode returns numpy array of shape (N, 384)
        embeddings = model.encode(texts_to_embed, show_progress_bar=False)
        embeddings = np.array(embeddings, dtype='float32')
        logger.info(f"save_index: Computed embeddings successfully in {time.time() - start_embed_time:.2f} seconds.")
        
        # 3. Create FAISS index L2
        logger.info(f"save_index: Ingesting embeddings into FAISS IndexFlatL2...")
        dimension = embeddings.shape[1]
        index = faiss.IndexFlatL2(dimension)
        index.add(embeddings)
        
        # 4. Save to files
        logger.info(f"save_index: Writing FAISS index binary to: {os.path.join(analysis_dir, 'index.faiss')}")
        faiss.write_index(index, os.path.join(analysis_dir, "index.faiss"))
        
        with open(os.path.join(analysis_dir, "chunks.json"), "w", encoding="utf-8") as f:
            json.dump(chunks_metadata, f, ensure_ascii=False, indent=2)
            
        return len(chunks_metadata)

    @classmethod
    def search(cls, analysis_id, query_text, k=4):
        """
        Loads FAISS index for analysis_id, embeds query, returns top k matching chunks.
        Returns: list: [{'text': ..., 'source_url': ..., 'title': ..., 'distance': ...}]
        """
        import faiss
        import numpy as np
        
        analysis_dir = cls._get_analysis_dir(analysis_id)
        index_path = os.path.join(analysis_dir, "index.faiss")
        chunks_path = os.path.join(analysis_dir, "chunks.json")
        
        if not os.path.exists(index_path) or not os.path.exists(chunks_path):
            raise FileNotFoundError("Vector index not found. Please analyze the website again.")
            
        # 1. Load index and chunks
        index = faiss.read_index(index_path)
        with open(chunks_path, "r", encoding="utf-8") as f:
            chunks_metadata = json.load(f)
            
        # 2. Embed query
        model = get_embedding_model()
        query_embed = model.encode([query_text], show_progress_bar=False)
        query_embed = np.array(query_embed, dtype='float32')
        
        # 3. Search index
        distances, indices = index.search(query_embed, k)
        
        results = []
        for dist, idx in zip(distances[0], indices[0]):
            # -1 signifies no match
            if idx != -1 and idx < len(chunks_metadata):
                chunk = chunks_metadata[idx].copy()
                chunk['distance'] = float(dist)
                results.append(chunk)
                
        return results

    @classmethod
    def delete_index(cls, analysis_id):
        analysis_dir = cls._get_analysis_dir(analysis_id)
        if os.path.exists(analysis_dir):
            shutil.rmtree(analysis_dir)

# Static documents representing python docs for cold-starts/Try Demo
PYTHON_DOCS_DEMO_PAGES = [
    {
        'url': 'https://docs.python.org/3/tutorial/venv.html',
        'title': 'Virtual Environments and Packages - Python Documentation',
        'text': """Python applications will often use packages and modules that don't come as part of the standard library. Applications will sometimes need a specific version of a library, because the application may require that a particular bug has been fixed or the application may be written using an obsolete version of the library's interface.

This means it may not be possible for one Python installation to meet the requirements of every application. If application A needs version 1.0 of a particular module but application B needs version 2.0, then the requirements are in conflict and installing either version 1.0 or 2.0 will leave one application unable to run.

The solution for this problem is to create a virtual environment, a self-contained directory tree that contains a Python installation for a particular version of Python, plus a number of additional packages.

Different applications can then use different virtual environments. To resolve the earlier example of conflicting requirements, application A can have its own virtual environment with version 1.0 installed while application B has another virtual environment with version 2.0. If application B requires a library be upgraded to version 3.0, this will not affect application A's environment."""
    },
    {
        'url': 'https://docs.python.org/3/tutorial/index.html',
        'title': 'The Python Tutorial - Python Documentation',
        'text': """Python is an easy to learn, powerful programming language. It has efficient high-level data structures and a simple but effective approach to object-oriented programming. Python's elegant syntax and dynamic typing, together with its interpreted nature, make it an ideal language for scripting and rapid application development in many areas on most platforms.

The Python interpreter and the extensive standard library are freely available in source or binary form for all major platforms from the Python Web site, https://www.python.org/, and may be freely distributed. The same site also contains distributions of and pointers to many free third party Python modules, programs and tools, and additional documentation.

The Python interpreter is easily extended with new functions and data types implemented in C or C++ (or other languages callable from C). Python is also suitable as an extension language for customizable applications.

This tutorial does not attempt to be comprehensive and cover every single feature, or even every commonly used feature. Instead, it introduces many of Python's most noteworthy features, and will give you a good idea of the language's flavor and style. After reading it, you will be able to read and write Python modules and programs, and you will be ready to learn more about the various Python library modules described in The Python Standard Library."""
    },
    {
        'url': 'https://docs.python.org/3/about.html',
        'title': 'About Python documentation - Python Documentation',
        'text': """Python's documentation is generated from reStructuredText sources using Sphinx, a document generator. Sphinx reads these text files and formats them into HTML pages for browser viewing, PDF files for printing, or EPUB files for e-readers.

The documentation is written using light-weight markup syntax, which makes it simple to write and update. High quality documentation has always been a key feature of Python, contributing significantly to its rapid adoption and the growth of the Python user community.

The documentation contains references, tutorials, setup instructions, library guides, and how-tos. It is updated continuously alongside Python language releases to ensure accuracy."""
    }
]

def seed_demo_data(analysis_id):
    """
    Automatically creates the demonstration FAISS index in the storage dir.
    Guarantees Try Demo works instantly.
    """
    logger.info(f"Seeding Python Docs demo data for analysis_id {analysis_id}...")
    num_chunks = FAISSVectorStore.save_index(analysis_id, PYTHON_DOCS_DEMO_PAGES)
    logger.info(f"Python Docs demo data indexed successfully with {num_chunks} chunks.")
    return num_chunks
