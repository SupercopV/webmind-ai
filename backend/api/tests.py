import os
import uuid
import socket
from unittest.mock import patch, MagicMock
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from django.test import TestCase

from api.models import Analysis, Source, ChatMessage
from api.crawler import check_ssrf_safety, extract_text_and_links
from api.storage import chunk_text


class CrawlerUnitTests(TestCase):
    """
    Unit tests for the Crawler and SSRF safety checker.
    """
    def test_ssrf_safety_valid(self):
        # We assume standard public domains have public IPs
        is_safe, error = check_ssrf_safety("https://docs.python.org/3/")
        self.assertTrue(is_safe)
        self.assertIsNone(error)

    def test_ssrf_safety_invalid_scheme(self):
        is_safe, error = check_ssrf_safety("ftp://example.com")
        self.assertFalse(is_safe)
        self.assertIn("Unsupported protocol", error)

        is_safe, error = check_ssrf_safety("file:///etc/passwd")
        self.assertFalse(is_safe)
        self.assertIn("Unsupported protocol", error)

    @patch('socket.getaddrinfo')
    def test_ssrf_safety_private_ip(self, mock_getaddrinfo):
        # Mock DNS resolution to loopback / local subnets
        mock_getaddrinfo.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 80))]
        is_safe, error = check_ssrf_safety("https://internal-service.local")
        self.assertFalse(is_safe)
        self.assertIn("Accessing private or local networks", error)

        mock_getaddrinfo.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.168.1.100', 80))]
        is_safe, error = check_ssrf_safety("https://internal.net")
        self.assertFalse(is_safe)

    def test_text_extraction(self):
        html = """
        <html>
            <head><title>Test Page Title</title></head>
            <body>
                <nav>Navigation Block - Decomposed</nav>
                <main>
                    <h1>Header Element</h1>
                    <p>This is a solid readable paragraph containing meaningful technical terms.</p>
                </main>
                <footer>Footer - Decomposed</footer>
            </body>
        </html>
        """
        text, title, links = extract_text_and_links(html, "https://example.com/start")
        self.assertEqual(title, "Test Page Title")
        # should contain the main content
        self.assertIn("This is a solid readable paragraph", text)
        self.assertNotIn("Navigation Block", text)
        self.assertNotIn("Footer - Decomposed", text)

    def test_text_chunking(self):
        text = "word " * 500  # 500 words
        chunks = chunk_text(text, chunk_size=200, overlap=50)
        # Should result in multiple chunks
        self.assertTrue(len(chunks) > 1)
        # Chunks must have correct length
        self.assertTrue(len(chunks[0].split()) <= 200)


class APITests(APITestCase):
    """
    Functional view endpoints test suite using mocked vector database services and LLMs.
    """
    def setUp(self):
        # Enable rate limiting debug checks if needed
        pass

    def test_health_check(self):
        url = reverse('health_check')
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'healthy')

    @patch('api.views.seed_demo_data')
    def test_analyze_website_demo_mode(self, mock_seed_demo):
        mock_seed_demo.return_value = 10
        url = reverse('analyze')
        
        # Test demo mode trigger
        response = self.client.post(url, {"url": "https://docs.python.org/3/", "is_demo": True})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['status'], 'completed')
        self.assertEqual(response.data['page_count'], 3)
        
        # Ensure database structure created
        analysis_id = response.data['id']
        analysis = Analysis.objects.filter(id=analysis_id).first()
        self.assertIsNotNone(analysis)
        self.assertEqual(analysis.sources.count(), 3)

    def test_analyze_website_invalid_ssrf(self):
        # Trigger SSRF block
        url = reverse('analyze')
        response = self.client.post(url, {"url": "https://127.0.0.1/admin"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    @patch('api.views.select_model')
    @patch('api.storage.FAISSVectorStore.search')
    def test_chat_success(self, mock_faiss_search, mock_select_model):
        # 1. Create a mock completed analysis
        analysis = Analysis.objects.create(
            url="https://example.com",
            title="Example Docs",
            status="completed",
            page_count=1,
            chunk_count=2
        )
        
        # 2. Mock FAISS semantic search results
        mock_faiss_search.return_value = [{
            'title': "Example Docs",
            'source_url': "https://example.com/page1",
            'text': "Python is an interpreted scripting language.",
            'chunk_index': 0
        }]
        
        # 3. Mock Groq LLM response
        mock_chat_groq = MagicMock()
        mock_response = MagicMock()
        mock_response.content = "Answer: Python is interpreted."
        mock_chat_groq.invoke.return_value = mock_response
        mock_select_model.return_value = mock_chat_groq
        
        # 4. Trigger direct chat
        url = reverse('chat')
        response = self.client.post(url, {
            "analysis_id": str(analysis.id),
            "question": "What is Python?"
        })
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("Answer", response.data['answer'])
        self.assertEqual(len(response.data['sources']), 1)
        self.assertEqual(response.data['sources'][0]['url'], "https://example.com/page1")
        
        # Validate message saved in database
        self.assertEqual(ChatMessage.objects.filter(analysis=analysis).count(), 1)

    @patch('api.views.select_model')
    def test_chat_groq_missing_key_failure(self, mock_select_model):
        analysis = Analysis.objects.create(
            url="https://example.com",
            title="Example Docs",
            status="completed"
        )
        
        # Mock missing key error
        mock_select_model.side_effect = ValueError("AI service isn't configured. Please add GROQ_API_KEY.")
        
        url = reverse('chat')
        response = self.client.post(url, {
            "analysis_id": str(analysis.id),
            "question": "What is Python?"
        })
        
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIn("AI service isn't configured", response.data['error'])

    @patch('api.views.run_agent')
    @patch('api.views.select_model')
    def test_agent_chat_success(self, mock_select_model, mock_run_agent):
        analysis = Analysis.objects.create(
            url="https://example.com",
            title="Example Docs",
            status="completed"
        )
        
        # Mock LangGraph return state
        mock_run_agent.return_value = {
            "success": True,
            "answer": "Grounded agent response.",
            "sources": [{'title': "Example Docs", 'url': "https://example.com"}],
            "activity": ["Understanding question", "Searching knowledge base", "Generating answer"]
        }
        mock_select_model.return_value = MagicMock() # Key validator bypass
        
        url = reverse('agent_chat')
        response = self.client.post(url, {
            "analysis_id": str(analysis.id),
            "question": "What is Python?"
        })
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['answer'], "Grounded agent response.")
        self.assertEqual(len(response.data['activity']), 3)


class TFIDFFAISSTests(TestCase):
    """
    Tests for TF-IDF Vectorization and FAISS IndexFlatIP indexing and search.
    """
    def test_tfidf_and_faiss_lifecycle(self):
        import numpy as np
        import faiss
        import pickle
        from sklearn.feature_extraction.text import TfidfVectorizer
        
        # Test documents
        documents = [
            {"text": "Python is a high-level programming language.", "title": "Doc 1", "url": "http://example.com/1"},
            {"text": "Django is a Python web framework.", "title": "Doc 2", "url": "http://example.com/2"},
            {"text": "FAISS is a library for efficient similarity search.", "title": "Doc 3", "url": "http://example.com/3"}
        ]
        
        # Vocab and fitting
        texts = [doc["text"] for doc in documents]
        vectorizer = TfidfVectorizer(stop_words='english', norm='l2')
        X = vectorizer.fit_transform(texts)
        embeddings = X.toarray().astype('float32')
        
        # Assert L2 norm is 1
        norms = np.linalg.norm(embeddings, axis=1)
        for norm in norms:
            if norm > 0:
                self.assertAlmostEqual(norm, 1.0, places=5)
                
        # Index FlatIP
        dimension = embeddings.shape[1]
        index = faiss.IndexFlatIP(dimension)
        index.add(embeddings)
        self.assertEqual(index.ntotal, 3)
        
        # Search query
        query_text = "python programming"
        query_matrix = vectorizer.transform([query_text])
        query_embed = query_matrix.toarray().astype('float32')
        q_norm = np.linalg.norm(query_embed, axis=1)
        if q_norm[0] > 0:
            query_embed = query_embed / q_norm[0]
            
        distances, indices = index.search(query_embed, 1)
        # Should match Doc 1
        self.assertEqual(indices[0][0], 0)
        
        # Persistence
        temp_pkl_path = "tmp_tfidf.pkl"
        with open(temp_pkl_path, "wb") as f:
            pickle.dump(vectorizer, f)
            
        self.assertTrue(os.path.exists(temp_pkl_path))
        
        # Reload
        with open(temp_pkl_path, "rb") as f:
            loaded_vectorizer = pickle.load(f)
        os.remove(temp_pkl_path)
        
        new_q_mat = loaded_vectorizer.transform([query_text])
        self.assertEqual(new_q_mat.shape, query_matrix.shape)


class AnalysisLifecycleTests(APITestCase):
    """
    Tests checking serialisation dynamics and worker statuses.
    """
    def test_serializer_fields(self):
        from api.serializers import AnalysisSerializer
        analysis = Analysis.objects.create(
            url="https://example.com",
            title="Temp Title",
            status="processing"
        )
        serializer = AnalysisSerializer(analysis)
        data = serializer.data
        self.assertEqual(data['status'], 'processing')
        self.assertEqual(data['progress'], 50)
        self.assertEqual(data['message'], 'Indexing website...')
        self.assertIsNone(data['error_message'])

    def test_failed_analysis_stores_error(self):
        # Create failed analysis
        analysis = Analysis.objects.create(
            url="https://example.com",
            title="Temp Title",
            status="failed",
            error_message="Connection aborted by target host."
        )
        from api.serializers import AnalysisSerializer
        serializer = AnalysisSerializer(analysis)
        data = serializer.data
        self.assertEqual(data['status'], 'failed')
        self.assertEqual(data['progress'], 100)
        self.assertEqual(data['message'], "Connection aborted by target host.")
        self.assertEqual(data['error_message'], "Connection aborted by target host.")

    @patch('api.views.crawl_website')
    def test_analyze_worker_failure(self, mock_crawl):
        # Force crawler exception
        mock_crawl.side_effect = Exception("Crawler connection timed out")
        
        analysis = Analysis.objects.create(
            url="https://example.com",
            status="pending"
        )
        
        from api.views import analyze_worker
        analyze_worker(analysis.id, "https://example.com")
        
        # Refresh and check state
        analysis.refresh_from_db()
        self.assertEqual(analysis.status, "failed")
        self.assertEqual(analysis.error_message, "Crawler connection timed out")

