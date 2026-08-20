import logging
import threading
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from api.models import Analysis, Source, ChatMessage
from api.serializers import AnalysisSerializer, SourceSerializer, ChatMessageSerializer
from api.crawler import crawl_website, check_ssrf_safety
from api.storage import FAISSVectorStore, seed_demo_data
from api.workflow import run_agent, select_model

logger = logging.getLogger(__name__)

# System-wide lock for embedding generation to limit RAM spikes on Free Tier
emb_lock = threading.Lock()

def analyze_worker(analysis_id, url):
    """
    Background worker thread to scrape pages, generate embeddings and persist local FAISS index.
    """
    analysis = Analysis.objects.filter(id=analysis_id).first()
    if not analysis:
        return
        
    analysis.status = 'processing'
    analysis.save()
    
    logger.info(f"analyze_worker: Starting background analysis worker for URL: {url} (ID: {analysis_id})")
    
    try:
        # Crawl website (limit 5 pages)
        logger.info(f"analyze_worker: Initializing safety crawler for: {url}")
        pages = crawl_website(url, max_pages=5)
        if not pages:
            raise ValueError("We couldn't find enough readable content on this page.")
            
        logger.info(f"analyze_worker: Crawler finished. Crawled {len(pages)} pages successfully.")
        
        # Serialize sources and setup SQLite tables
        sources_created = []
        for page in pages:
            src = Source.objects.create(
                analysis=analysis,
                url=page['url'],
                title=page['title'][:500] if page['title'] else page['url']
            )
            sources_created.append(src)
            
        logger.info(f"analyze_worker: Registered {len(sources_created)} source records in SQLite database.")
            
        # Embed and index FAISS (Thread-locked to prevent OOM)
        logger.info(f"analyze_worker: Requesting thread lock for FAISS indexing...")
        with emb_lock:
            logger.info(f"analyze_worker: Lock acquired. Computing embeddings and saving FAISS index...")
            chunk_count = FAISSVectorStore.save_index(analysis_id, pages)
            logger.info(f"analyze_worker: Index compiled. Releasing thread lock.")
            
        analysis.title = pages[0]['title'][:500] if pages[0]['title'] else url
        analysis.page_count = len(pages)
        analysis.chunk_count = chunk_count
        analysis.status = 'completed'
        analysis.save()
        logger.info(f"analyze_worker: Analysis {analysis_id} completed successfully.")
        
    except Exception as e:
        logger.error(f"analyze_worker: Analysis {analysis_id} failed: {str(e)}")
        analysis.status = 'failed'
        analysis.save()

@api_view(['GET'])
def health_check(request):
    """
    System Health Status Check.
    """
    return Response({
        "status": "healthy",
        "service": "WebMind AI"
    })

@api_view(['POST'])
@throttle_classes([AnonRateThrottle])
def analyze_website_view(request):
    """
    Accepts website URL, executes SSRF checks, and initiates scraping/indexing.
    Supports is_demo=True for cloning Python Doc demo data instantly.
    """
    url = request.data.get('url', '').strip()
    is_demo = request.data.get('is_demo', False)
    
    if not url:
        return Response({"error": "Please enter a valid website URL."}, status=status.HTTP_400_BAD_REQUEST)
        
    # Standard security protocols: reject private IPs/SSRF attempts
    is_safe, error_msg = check_ssrf_safety(url)
    if not is_safe:
        return Response({"error": error_msg}, status=status.HTTP_400_BAD_REQUEST)
        
    try:
        # Check limit: maximum analyses per session / system limit
        # Instantiating DB object
        analysis = Analysis.objects.create(url=url, status='pending')
        
        # Recruiter instant demo bypass
        if is_demo or "docs.python.org/3" in url:
            # Seed demo FAISS & DB sources immediately
            from api.storage import PYTHON_DOCS_DEMO_PAGES
            
            for page in PYTHON_DOCS_DEMO_PAGES:
                Source.objects.create(
                    analysis=analysis,
                    url=page['url'],
                    title=page['title']
                )
            # Run FAISS indexing synchronously (pre-seeded, very fast)
            chunk_count = seed_demo_data(analysis.id)
            
            analysis.title = "Virtual Environments and Packages - Python Documentation"
            analysis.page_count = len(PYTHON_DOCS_DEMO_PAGES)
            analysis.chunk_count = chunk_count
            analysis.status = 'completed'
            analysis.save()
            
            serializer = AnalysisSerializer(analysis)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
            
        # Live run: spin off background process to prevent request timeouts
        thread = threading.Thread(target=analyze_worker, args=(analysis.id, url))
        thread.daemon = True
        thread.start()
        
        serializer = AnalysisSerializer(analysis)
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)
        
    except Exception as e:
        logger.error(f"Failed to initialize analysis request: {str(e)}")
        return Response({"error": "We couldn't initialize website analysis. Please try again."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def get_analysis_view(request, id):
    """
    Returns progress / details on a specific analysis action.
    """
    analysis = get_object_or_404(Analysis, id=id)
    serializer = AnalysisSerializer(analysis)
    return Response(serializer.data)

@api_view(['POST'])
@throttle_classes([AnonRateThrottle])
def chat_view(request):
    """
    Direct endpoint representing core RAG pipelines.
    Runs retrieval and directly queries Groq model.
    """
    analysis_id = request.data.get('analysis_id')
    question = request.data.get('question', '').strip()
    
    if not analysis_id or not question:
        return Response({"error": "Missing analysis ID or question query."}, status=status.HTTP_400_BAD_REQUEST)
        
    analysis = get_object_or_404(Analysis, id=analysis_id)
    if analysis.status != 'completed':
         return Response({"error": "Website ingestion is not completed yet."}, status=status.HTTP_400_BAD_REQUEST)
         
    # Check if Groq is available
    try:
        llm = select_model()
    except ValueError as val_err:
        return Response({"error": str(val_err)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        
    try:
        # Retrieve context
        results = FAISSVectorStore.search(analysis_id, question, k=4)
        
        # Build prompt
        context = ""
        sources = []
        for i, res in enumerate(results):
            context += f"Source [{i+1}] - {res['title']} ({res['source_url']}):\n{res['text']}\n\n"
            sources.append({
                'title': res['title'],
                'url': res['source_url']
            })
            
        # Deduplicate sources
        seen = set()
        unique_sources = []
        for s in sources:
            tup = (s['title'], s['url'])
            if tup not in seen:
                seen.add(tup)
                unique_sources.append(s)
                
        prompt = (
            "You are WebMind AI, a website research assistant.\n"
            "Answer the user's question using ONLY the provided retrieved website context.\n"
            "If the context does not contain enough information, clearly say that the information was not found in the analyzed website.\n"
            "Do not invent facts or fabricate sources.\n"
            "Keep answers concise but useful. Format answers nicely in markdown.\n\n"
            f"Retrieved Context:\n{context}\n\n"
            f"Question: {question}"
        )
        
        response = llm.invoke(prompt)
        answer = response.content
        
        # Save message log
        ChatMessage.objects.create(
            analysis=analysis,
            question=question,
            answer=answer
        )
        
        return Response({
            "answer": answer,
            "sources": unique_sources
        })
        
    except Exception as e:
        logger.error(f"Chat failed: {str(e)}")
        if "configured" in str(e) or "GROQ_API_KEY" in str(e):
             return Response({"error": "AI service isn't configured. Please add GROQ_API_KEY."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"error": "The AI service is temporarily unavailable. Please try again."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
@throttle_classes([AnonRateThrottle])
def agent_chat_view(request):
    """
    Executes LangGraph agent routing, retrieve from local FAISS, and query Groq.
    Returns status steps / activity list.
    """
    analysis_id = request.data.get('analysis_id')
    question = request.data.get('question', '').strip()
    
    if not analysis_id or not question:
         return Response({"error": "Missing analysis ID or question query."}, status=status.HTTP_400_BAD_REQUEST)
         
    analysis = get_object_or_404(Analysis, id=analysis_id)
    if analysis.status != 'completed':
         return Response({"error": "Website ingestion is not completed yet."}, status=status.HTTP_400_BAD_REQUEST)
         
    # Check if Groq is configured
    try:
        select_model()
    except ValueError as val_err:
        # Return exact error response requested
        return Response({"error": str(val_err)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        
    res = run_agent(analysis_id, question)
    
    if not res["success"]:
        err_msg = res.get("error", "Agent execution error")
        if "configured" in err_msg or "GROQ_API_KEY" in err_msg:
            return Response({"error": "AI service isn't configured. Please add GROQ_API_KEY."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"error": "The AI service is temporarily unavailable. Please try again."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
    # Save log
    ChatMessage.objects.create(
        analysis=analysis,
        question=question,
        answer=res["answer"]
    )
    
    return Response({
        "answer": res["answer"],
        "sources": res["sources"],
        "activity": res["activity"]
    })

@api_view(['GET'])
def get_sources_view(request, id):
    """
    Returns lists of all sources crawled for this analysis.
    """
    analysis = get_object_or_404(Analysis, id=id)
    sources = Source.objects.filter(analysis=analysis)
    serializer = SourceSerializer(sources, many=True)
    return Response(serializer.data)
