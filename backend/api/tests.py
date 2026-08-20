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
