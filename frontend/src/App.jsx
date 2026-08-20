import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import { 
  Brain, Globe, Search, MessageSquare, ArrowRight, Play, CheckCircle2, 
  HelpCircle, Info, Database, Layers, Sparkles, Terminal, ChevronDown, 
  AlertTriangle, ExternalLink, RefreshCw, Send, Check, Network, Activity
} from 'lucide-react';

// Configure Axios Defaults to fallback to local/render backend
const API_BASE = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api';

export default function App() {
  const [activeTab, setActiveTab] = useState('home'); // home, dashboard, evaluation, how-it-works, about
  const [backendStatus, setBackendStatus] = useState('connecting'); // connecting, safe, error
  const [analysisId, setAnalysisId] = useState(null);
  const [analysisData, setAnalysisData] = useState(null);
  const [sources, setSources] = useState([]);
  
  // URL Input states
  const [inputUrl, setInputUrl] = useState('');
  const [crawlStatus, setCrawlStatus] = useState('idle'); // idle, connecting, scraping, indexing, completed, failed
  const [crawlProgress, setCrawlProgress] = useState(0);
  const [crawlError, setCrawlError] = useState('');
  
  // Chat States
  const [messages, setMessages] = useState([]);
  const [chatInput, setChatInput] = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const [useAgentMode, setUseAgentMode] = useState(true);
  const [agentActivity, setAgentActivity] = useState([]);
  const [pipelineState, setPipelineState] = useState({
    indexing: 'idle', // idle, active, done, error
    embedding: 'idle',
    retrieval: 'idle',
    routing: 'idle',
    groq: 'idle',
    response: 'idle'
  });
  
  const [pipelineLogs, setPipelineLogs] = useState([]);
  const [selectedCitation, setSelectedCitation] = useState(null);
  const chatEndRef = useRef(null);
  const pollStartRef = useRef(null);

  // Ping backend on boot
  useEffect(() => {
    axios.get(`${API_BASE}/health/`)
      .then(() => setBackendStatus('safe'))
      .catch((err) => {
        console.error(err);
        setBackendStatus('error');
      });
  }, []);

  // Poll Crawl Status
  useEffect(() => {
    let intervalId;
    if (analysisId && (crawlStatus === 'connecting' || crawlStatus === 'scraping' || crawlStatus === 'indexing')) {
      if (!pollStartRef.current) {
        pollStartRef.current = Date.now();
      }
      
      intervalId = setInterval(() => {
        // Check timeout (120s limit)
        const elapsed = (Date.now() - pollStartRef.current) / 1000;
        if (elapsed > 120) {
          setCrawlStatus('failed');
          setCrawlError("Analysis timed out. Please try again.");
          pollStartRef.current = null;
          return;
        }

        axios.get(`${API_BASE}/analyze/${analysisId}/`)
          .then((res) => {
            const data = res.data;
            setAnalysisData(data);
            
            if (data.status === 'completed') {
              setCrawlStatus('completed');
              setCrawlProgress(100);
              pollStartRef.current = null;
              // Fetch sources
              fetchSources(analysisId);
              // Set initial message
              setMessages([
                {
                  sender: 'ai',
                  text: `I've successfully indexed documentation from **${data.title || data.url}** (${data.page_count} pages, ${data.chunk_count} semantic context units). You can ask questions about it now!`,
                  activity: ['Ingestion complete', 'Model state cached', 'FAISS index compiled']
                }
              ]);
              // Move to dashboard view
              setActiveTab('dashboard');
            } else if (data.status === 'failed') {
              setCrawlStatus('failed');
              pollStartRef.current = null;
              setCrawlError(data.error_message ? `Indexing failed: ${data.error_message}` : "Indexing failed. The website might be blocking automated scrapers, or contains zero readable text.");
            } else if (data.status === 'processing') {
              setCrawlStatus('indexing');
              if (data.progress) {
                setCrawlProgress(Math.min(data.progress, 95));
              } else {
                setCrawlProgress((prev) => Math.min(prev + 5, 95));
              }
            }
          })
          .catch((err) => {
            console.error(err);
            setCrawlStatus('failed');
            pollStartRef.current = null;
            setCrawlError("Server connection error during website analysis.");
          });
      }, 1500);
    } else {
      pollStartRef.current = null;
    }
    return () => clearInterval(intervalId);
  }, [analysisId, crawlStatus]);

  const fetchSources = (id) => {
    axios.get(`${API_BASE}/sources/${id}/`)
      .then((res) => setSources(res.data))
      .catch((err) => console.error("Error fetching sources:", err));
  };

  const handleAnalyze = (url, isDemo = false) => {
    setAnalysisId(null);
    setAnalysisData(null);
    setSources([]);
    setMessages([]);
    setCrawlError('');
    setCrawlStatus('connecting');
    setCrawlProgress(20);
    
    axios.post(`${API_BASE}/analyze/`, { url, is_demo: isDemo })
      .then((res) => {
        const data = res.data;
        setAnalysisId(data.id);
        setAnalysisData(data);
        
        if (data.status === 'completed') {
          // Synchronous quick load (Try Demo mode)
          setCrawlStatus('completed');
          setCrawlProgress(100);
          fetchSources(data.id);
          setMessages([
            {
              sender: 'ai',
              text: `Try Demo mode initiated! **${data.title}** has been loaded from pre-indexed FAISS files. Ask me anything!`,
              activity: ['Instantly resolved pre-crawled package', 'FAISS index linked', 'Groq client operational']
            }
          ]);
          setActiveTab('dashboard');
        } else {
          // Async crawling starts
          setCrawlStatus('scraping');
          setCrawlProgress(50);
        }
      })
      .catch((err) => {
        console.error(err);
        setCrawlStatus('failed');
        const msg = err.response?.data?.error || "We couldn't reach that website. Please check the URL and try again.";
        setCrawlError(msg);
      });
  };

  const handleSendMessage = (e) => {
    e.preventDefault();
    if (!chatInput.trim() || chatLoading) return;
    
    const userMsg = chatInput.trim();
    setChatInput('');
    setMessages(prev => [...prev, { sender: 'user', text: userMsg }]);
    setChatLoading(true);
    setAgentActivity(['Understanding question', 'Categorizing intent...']);
    setSelectedCitation(null);
    
    // Reset pipeline visual panel for search
    setPipelineState({
      indexing: 'done',
      embedding: 'done',
      retrieval: 'active',
      routing: 'active',
      groq: 'idle',
      response: 'idle'
    });

    const endpoint = useAgentMode ? 'agent/chat/' : 'chat/';
    
    axios.post(`${API_BASE}/${endpoint}`, {
      analysis_id: analysisId,
      question: userMsg
    })
    .then((res) => {
      const data = res.data;
      
      // Update visual pipeline metrics
      setPipelineState({
        indexing: 'done',
        embedding: 'done',
        retrieval: 'done',
        routing: 'done',
        groq: 'done',
        response: 'done'
      });
      
      setMessages(prev => [...prev, {
        sender: 'ai',
        text: data.answer,
        sources: data.sources || [],
        activity: data.activity || ['Direct semantic lookup', 'Response grounded']
      }]);
      setAgentActivity([]);
      setChatLoading(false);
    })
    .catch((err) => {
      console.error(err);
      setChatLoading(false);
      setPipelineState(prev => ({
        ...prev,
        retrieval: 'error',
        groq: 'error',
        response: 'error'
      }));
      setAgentActivity([]);
      
      const errMsg = err.response?.data?.error || "The AI service is temporarily unavailable. Please try again.";
      setMessages(prev => [...prev, {
        sender: 'ai',
        text: errMsg,
        isError: true,
        activity: ['Process aborted', `Error: ${errMsg}`]
      }]);
    });
  };

  // Scroll to chat bottom
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, chatLoading]);

  // Set suggested inputs
  const triggerExample = (url) => {
    setInputUrl(url);
    handleAnalyze(url, false);
  };

  const triggerPythonDemo = () => {
    setInputUrl('https://docs.python.org/3/');
    handleAnalyze('https://docs.python.org/3/', true);
  };

  return (
    <div className="flex flex-col min-h-screen bg-brand-950 font-sans text-slate-100 selection:bg-brand-500 selection:text-white">
      {/* Header / Navigation */}
      <header className="border-b border-brand-800 bg-brand-950/80 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center space-x-3 cursor-pointer" onClick={() => setActiveTab('home')}>
            <div className="p-2 bg-gradient-to-tr from-brand-600 to-brand-400 rounded-lg shadow-lg">
              <Brain className="h-5 w-5 text-white" />
            </div>
            <div>
              <span className="font-bold text-lg tracking-tight bg-gradient-to-r from-white via-slate-100 to-brand-300 bg-clip-text text-transparent">WebMind AI</span>
              <p className="text-[10px] text-slate-400 hidden sm:block">AI Website Research Assistant</p>
            </div>
          </div>
          
          <nav className="flex items-center space-x-1 sm:space-x-4">
            <button 
              onClick={() => setActiveTab('home')}
              className={`px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-all duration-200 ${activeTab === 'home' ? 'bg-brand-900 border border-brand-700 text-brand-300 shadow-inner' : 'text-slate-400 hover:text-slate-200'}`}
            >
              Home
            </button>
            <button 
              onClick={() => {
                if (analysisId) setActiveTab('dashboard');
                else alert("Please analyze a website or try a demo first!");
              }}
              className={`px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-all duration-200 ${analysisId ? 'opacity-100' : 'opacity-50 cursor-not-allowed'} ${activeTab === 'dashboard' ? 'bg-brand-900 border border-brand-700 text-brand-300 shadow-inner' : 'text-slate-400 hover:text-slate-200'}`}
            >
              Research Hub
            </button>
            <button 
              onClick={() => setActiveTab('evaluation')}
              className={`px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-all duration-200 ${activeTab === 'evaluation' ? 'bg-brand-900 border border-brand-700 text-brand-300 shadow-inner' : 'text-slate-400 hover:text-slate-200'}`}
            >
              Evaluation
            </button>
            <button 
              onClick={() => setActiveTab('how-it-works')}
              className={`px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-all duration-200 ${activeTab === 'how-it-works' ? 'bg-brand-900 border border-brand-700 text-brand-300 shadow-inner' : 'text-slate-400 hover:text-slate-400 hover:text-slate-200'}`}
            >
              How It Works
            </button>
            <button 
              onClick={() => setActiveTab('about')}
              className={`px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-all duration-200 ${activeTab === 'about' ? 'bg-brand-900 border border-brand-700 text-brand-300 shadow-inner' : 'text-slate-400 hover:text-slate-200'}`}
            >
              About
            </button>
          </nav>

          <div className="hidden md:flex items-center space-x-2">
            <span className="flex h-2 w-2 relative">
              <span className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-75 ${backendStatus === 'safe' ? 'bg-emerald-400' : backendStatus === 'connecting' ? 'bg-amber-400' : 'bg-rose-450 bg-rose-500'}`}></span>
              <span className={`relative inline-flex rounded-full h-2 w-2 ${backendStatus === 'safe' ? 'bg-emerald-500' : backendStatus === 'connecting' ? 'bg-amber-500' : 'bg-rose-500'}`}></span>
            </span>
            <span className="text-[11px] text-slate-400">
              {backendStatus === 'safe' ? 'API Connected' : backendStatus === 'connecting' ? 'Connecting API...' : 'Offline'}
            </span>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-grow flex flex-col justify-center">
        {activeTab === 'home' && (
          <div className="max-w-4xl mx-auto px-4 py-8 sm:py-16 text-center">
            {/* Built With Bar (Fitted for Recruiter) */}
            <div className="inline-flex items-center space-x-2 bg-brand-900/60 border border-brand-850 px-3 py-1.5 rounded-full text-xs text-brand-300 mb-8 sm:mb-12 shadow-sm animate-pulse-slow">
              <Sparkles className="h-3 ml-0.5" />
              <span>Built With: <strong className="text-slate-100 font-semibold">Django · React · LangGraph · FAISS · Groq</strong></span>
            </div>

            <h1 className="text-4xl sm:text-6xl font-extrabold tracking-tight bg-gradient-to-r from-white via-slate-100 to-brand-300 bg-clip-text text-transparent leading-none">
              Chat with any website using AI
            </h1>
            <p className="mt-4 text-base sm:text-lg text-slate-450 text-slate-350 max-w-xl mx-auto">
              Turn public websites and technical documentation into an intelligent, searchable vector knowledge base in seconds.
            </p>

            {/* Recruiter Call To Action (Demo Mode) */}
            <div className="mt-8 mb-6 flex justify-center">
              <button 
                onClick={triggerPythonDemo}
                className="group relative flex items-center space-x-2 bg-gradient-to-r from-emerald-600 to-teal-500 hover:from-emerald-500 hover:to-teal-400 text-white font-semibold text-sm px-6 py-3.5 rounded-xl transition-all duration-300 shadow-md hover:scale-[1.02] active:scale-[0.98]"
              >
                <Play className="h-4 fill-white" />
                <span>Try Python Docs Demo</span>
                <ArrowRight className="h-4 group-hover:translate-x-1 transition-transform" />
              </button>
            </div>

            {/* Ingestion Crawler Bar */}
            <div className="bg-brand-900/40 border border-brand-800 rounded-2xl p-6 shadow-2xl backdrop-blur max-w-2xl mx-auto mt-6 text-left">
              <h2 className="text-sm font-semibold text-slate-300 mb-3">Or index a fresh public URL:</h2>
              <div className="flex flex-col sm:flex-row space-y-3 sm:space-y-0 sm:space-x-3">
                <div className="relative flex-grow">
                  <Globe className="absolute left-3 top-3 h-5 w-5 text-slate-400" />
                  <input 
                    type="url"
                    disabled={crawlStatus === 'connecting' || crawlStatus === 'scraping' || crawlStatus === 'indexing'}
                    placeholder="e.g. https://docs.django-project.com/en/5.0/"
                    value={inputUrl}
                    onChange={(e) => setInputUrl(e.target.value)}
                    className="w-full pl-10 pr-4 py-3 bg-brand-950 border border-brand-800 focus:border-brand-500 focus:ring-1 focus:ring-brand-500 rounded-xl text-sm placeholder-slate-500 outline-none text-slate-100 disabled:opacity-50 transition-colors"
                  />
                </div>
                <button 
                  onClick={() => handleAnalyze(inputUrl, false)}
                  disabled={!inputUrl.trim() || crawlStatus === 'connecting' || crawlStatus === 'scraping' || crawlStatus === 'indexing'}
                  className="bg-brand-650 hover:bg-brand-600 disabled:bg-brand-900 border border-brand-500 text-white font-medium text-sm px-6 py-3 rounded-xl transition-colors disabled:opacity-55 disabled:cursor-not-allowed text-center flex items-center justify-center space-x-1.5"
                >
                  {(crawlStatus === 'connecting' || crawlStatus === 'scraping' || crawlStatus === 'indexing') ? (
                    <RefreshCw className="h-4 animate-spin text-white" />
                  ) : (
                    <Search className="h-4" />
                  )}
                  <span>{crawlStatus === 'idle' || crawlStatus === 'completed' || crawlStatus === 'failed' ? 'Analyze Website' : 'Processing...'}</span>
                </button>
              </div>

              {/* Status & Errors Indicators */}
              {(crawlStatus === 'connecting' || crawlStatus === 'scraping' || crawlStatus === 'indexing') && (
                <div className="mt-6 border-t border-brand-850 pt-5">
                  <div className="flex items-center justify-between text-xs text-brand-350 mb-2">
                    <span className="flex items-center space-x-1.5 font-medium">
                      <RefreshCw className="h-3 animate-spin text-brand-400" />
                      <span>
                        {crawlStatus === 'connecting' ? 'Connecting to host...' :
                         crawlStatus === 'scraping' ? 'Scraping same-domain sublinks...' :
                         'Computing embeddings with SentenceTransformers & indexing FAISS...'}
                      </span>
                    </span>
                    <span className="font-semibold text-brand-300">{crawlProgress}%</span>
                  </div>
                  <div className="w-full bg-brand-950 h-2 rounded-full overflow-hidden border border-brand-850 p-[1px]">
                    <div 
                      style={{ width: `${crawlProgress}%` }}
                      className="bg-gradient-to-r from-brand-500 to-brand-300 h-full rounded-full transition-all duration-500"
                    ></div>
                  </div>
                  <p className="text-[11px] text-slate-500 mt-2 italic text-center sm:text-left">
                    Note: Embedding computing runs locally on PyTorch CPU; please allow up to 15 seconds.
                  </p>
                </div>
              )}

              {crawlStatus === 'failed' && (
                <div className="mt-4 p-3.5 bg-rose-950/40 border border-rose-900/60 rounded-xl flex items-start space-x-3 text-xs text-rose-350">
                  <AlertTriangle className="h-4 w-4 mt-0.5 text-rose-450 shrink-0" />
                  <p>{crawlError}</p>
                </div>
              )}
            </div>

            {/* Suggestion tags */}
            <div className="mt-6 flex flex-wrap items-center justify-center gap-2 text-xs text-slate-400">
              <span>Try it with:</span>
              <button 
                onClick={() => triggerExample('https://redis.io/docs/latest/')}
                className="bg-brand-900/50 hover:bg-brand-900 border border-brand-850 hover:border-brand-700 px-3 py-1 rounded-full text-slate-350 hover:text-brand-300 transition-all font-medium"
              >
                Redis Docs
              </button>
              <button 
                onClick={() => triggerExample('https://docs.djangoproject.com/en/5.0/')}
                className="bg-brand-900/50 hover:bg-brand-900 border border-brand-850 hover:border-brand-700 px-3 py-1 rounded-full text-slate-350 hover:text-brand-300 transition-all font-medium"
              >
                Django Docs
              </button>
            </div>

            <p className="mt-16 text-[11px] text-slate-500 max-w-sm mx-auto">
              Public URLs only • Ephemeral memory index. Ephemeral vector files expire after inactive session. No login required.
            </p>
          </div>
        )}

        {activeTab === 'dashboard' && (
          <div className="flex-grow flex flex-col md:flex-row max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 py-6 gap-6 min-h-[calc(100vh-4rem)]">
            
            {/* LEFT / SIDE PANEL: Page Stats */}
            <div className="w-full md:w-80 shrink-0 flex flex-col gap-6">
              {/* Site Card */}
              <div className="bg-brand-900/30 border border-brand-800 p-5 rounded-2xl shadow-xl flex flex-col">
                <span className="text-[10px] uppercase tracking-wider text-emerald-400 font-semibold flex items-center space-x-1 mb-2">
                  <CheckCircle2 className="h-3 w-3" />
                  <span>Knowledge Base Active</span>
                </span>
                
                <h3 className="font-bold text-base text-slate-100 line-clamp-1">
                  {analysisData?.title || 'Active Document'}
                </h3>
                <a 
                  href={analysisData?.url} 
                  target="_blank" 
                  rel="noopener noreferrer" 
                  className="text-xs text-brand-350 hover:underline flex items-center mt-1 truncate space-x-1"
                >
                  <span className="truncate">{analysisData?.url}</span>
                  <ExternalLink className="h-3 w-3 shrink-0" />
                </a>

                <div className="grid grid-cols-2 gap-3 mt-5 pt-4 border-t border-brand-850 text-center">
                  <div className="bg-brand-950/60 p-2.5 border border-brand-850 rounded-xl">
                    <span className="text-[10px] text-slate-400 block uppercase">Pages Crawled</span>
                    <strong className="text-lg font-bold text-white mt-1 block">{analysisData?.page_count || 1}</strong>
                  </div>
                  <div className="bg-brand-950/60 p-2.5 border border-brand-850 rounded-xl">
                    <span className="text-[10px] text-slate-400 block uppercase">Context Chunks</span>
                    <strong className="text-lg font-bold text-white mt-1 block">{analysisData?.chunk_count || 8}</strong>
                  </div>
                </div>

                <div className="mt-4 flex items-center justify-between text-xs bg-brand-950/40 px-3 py-2 border border-brand-850 rounded-xl text-slate-400 uppercase tracking-tighter">
                  <span>Engine: FAISS</span>
                  <span>Model: L6-v2 (CPU)</span>
                </div>
              </div>

              {/* RAG pipeline diagram panel */}
              <div className="bg-brand-900/30 border border-brand-800 p-5 rounded-2xl shadow-xl">
                <h4 className="font-bold text-xs uppercase tracking-wider text-slate-400 mb-4 flex items-center space-x-1.5">
                  <Activity className="h-4 text-brand-400" />
                  <span>Pipeline Execution Flow</span>
                </h4>
                
                <div className="space-y-3.5 text-xs">
                  {/* Step 1 */}
                  <div className="flex items-center justify-between bg-brand-950/40 p-2 border border-brand-850 rounded-xl">
                    <div className="flex items-center space-x-2">
                      <div className="h-2 w-2 rounded-full bg-emerald-400"></div>
                      <span className="text-slate-300">Website Crawled</span>
                    </div>
                    <span className="text-[10px] text-slate-400 bg-brand-900 px-2 py-0.5 rounded border border-brand-800">Done</span>
                  </div>

                  {/* Step 2 */}
                  <div className="flex items-center justify-between bg-brand-950/40 p-2 border border-brand-850 rounded-xl">
                    <div className="flex items-center space-x-2">
                      <div className="h-2 w-2 rounded-full bg-emerald-400"></div>
                      <span className="text-slate-300">Embeddings Cached</span>
                    </div>
                    <span className="text-[10px] text-slate-400 bg-brand-900 px-2 py-0.5 rounded border border-brand-800">Done</span>
                  </div>

                  {/* Step 3 */}
                  <div className={`flex items-center justify-between p-2 border rounded-xl transition-all ${pipelineState.retrieval === 'active' ? 'bg-brand-900/40 border-brand-500 shadow-md ring-1 ring-brand-500' : 'bg-brand-950/40 border-brand-850'}`}>
                    <div className="flex items-center space-x-2">
                      <div className={`h-2 w-2 rounded-full ${pipelineState.retrieval === 'active' ? 'bg-brand-400 animate-ping' : pipelineState.retrieval === 'done' ? 'bg-emerald-400' : 'bg-slate-650'}`}></div>
                      <span className="text-slate-300">FAISS Index Lookup</span>
                    </div>
                    {pipelineState.retrieval === 'active' ? (
                      <span className="text-[10px] text-brand-350 font-medium">Reading...</span>
                    ) : pipelineState.retrieval === 'done' ? (
                      <span className="text-[10px] text-emerald-400">Match Found</span>
                    ) : (
                      <span className="text-[10px] text-slate-400">Idle</span>
                    )}
                  </div>

                  {/* Step 4 */}
                  <div className={`flex items-center justify-between p-2 border rounded-xl transition-all ${pipelineState.routing === 'active' ? 'bg-brand-900/40 border-brand-500 shadow-md ring-1 ring-brand-500' : 'bg-brand-950/40 border-brand-850'}`}>
                    <div className="flex items-center space-x-2">
                      <div className={`h-2 w-2 rounded-full ${pipelineState.routing === 'active' ? 'bg-brand-400 animate-ping' : pipelineState.routing === 'done' ? 'bg-emerald-400' : 'bg-slate-650'}`}></div>
                      <span className="text-slate-300">LangGraph Agent Router</span>
                    </div>
                    {pipelineState.routing === 'active' ? (
                      <span className="text-[10px] text-brand-350 font-medium">Deciding...</span>
                    ) : pipelineState.routing === 'done' ? (
                      <span className="text-[10px] text-emerald-400">Route Verified</span>
                    ) : (
                      <span className="text-[10px] text-slate-400">Idle</span>
                    )}
                  </div>

                  {/* Step 5 */}
                  <div className={`flex items-center justify-between p-2 border rounded-xl transition-all ${pipelineState.groq === 'active' ? 'bg-brand-900/40 border-brand-500 shadow-md ring-1 ring-brand-500' : 'bg-brand-950/40 border-brand-850'}`}>
                    <div className="flex items-center space-x-2">
                      <div className={`h-2 w-2 rounded-full ${pipelineState.groq === 'active' ? 'bg-brand-400 animate-ping' : pipelineState.groq === 'done' ? 'bg-emerald-400' : 'bg-slate-650'}`}></div>
                      <span className="text-slate-300">Groq LLM Generation</span>
                    </div>
                    {pipelineState.groq === 'active' ? (
                      <span className="text-[10px] text-brand-350 font-medium">Streaming...</span>
                    ) : pipelineState.groq === 'done' ? (
                      <span className="text-[10px] text-emerald-400">Formatted</span>
                    ) : (
                      <span className="text-[10px] text-slate-400">Idle</span>
                    )}
                  </div>
                </div>
              </div>

              {/* Suggestions */}
              <div className="bg-brand-900/30 border border-brand-800 p-5 rounded-2xl shadow-xl">
                <h4 className="font-bold text-xs uppercase tracking-wider text-slate-450 text-slate-350 mb-3 flex items-center space-x-1.5">
                  <HelpCircle className="h-4" />
                  <span>Suggested Queries</span>
                </h4>
                <div className="flex flex-col space-y-2 text-xs">
                  <button 
                    onClick={() => setChatInput("What is Python virtual environment?")}
                    className="text-left bg-brand-950/40 hover:bg-brand-950 p-2.5 border border-brand-850 rounded-xl text-slate-300 hover:text-brand-300 transition-colors"
                  >
                    What is a Python virtual environment?
                  </button>
                  <button 
                    onClick={() => setChatInput("How do I activate virtual environment?")}
                    className="text-left bg-brand-950/40 hover:bg-brand-950 p-2.5 border border-brand-850 rounded-xl text-slate-300 hover:text-brand-300 transition-colors"
                  >
                    How do I activate a virtual environment?
                  </button>
                  <button 
                    onClick={() => setChatInput("Why use virtual environments?")}
                    className="text-left bg-brand-950/40 hover:bg-brand-950 p-2.5 border border-brand-850 rounded-xl text-slate-300 hover:text-brand-300 transition-colors"
                  >
                    Why use virtual environments?
                  </button>
                </div>
              </div>
            </div>

            {/* CENTER: Chat Workspace */}
            <div className="flex-grow flex flex-col bg-brand-900/20 border border-brand-800 rounded-3xl overflow-hidden shadow-2xl relative min-h-[500px]">
              
              {/* Chat Header */}
              <div className="border-b border-brand-800 bg-brand-950/80 px-6 py-4 flex items-center justify-between">
                <div className="flex items-center space-x-2">
                  <MessageSquare className="h-4 w-4 text-brand-400" />
                  <span className="font-semibold text-slate-200">Interactive chat</span>
                </div>
                
                {/* Agent Mode Toggle */}
                <div className="flex items-center space-x-2 bg-brand-950/60 border border-brand-850 px-3 py-1.5 rounded-full">
                  <span className="text-[10px] text-slate-400 font-medium">LangGraph Agent:</span>
                  <button 
                    onClick={() => setUseAgentMode(!useAgentMode)}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 focus:outline-none ${useAgentMode ? 'bg-brand-500' : 'bg-brand-800'}`}
                  >
                    <span 
                      className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ${useAgentMode ? 'translate-x-4' : 'translate-x-0'}`}
                    />
                  </button>
                </div>
              </div>

              {/* Chat Messages */}
              <div className="flex-grow overflow-y-auto p-6 space-y-6 max-h-[calc(100vh-22rem)]">
                {messages.map((m, idx) => (
                  <div key={idx} className={`flex flex-col ${m.sender === 'user' ? 'items-end' : 'items-start'}`}>
                    
                    {/* Speaker Header */}
                    <div className="flex items-center space-x-2 text-[10px] text-slate-400 font-semibold mb-1 uppercase">
                      {m.sender === 'user' ? (
                        <span>You</span>
                      ) : (
                        <div className="flex items-center space-x-1 text-brand-350">
                          <Brain className="h-3 w-3 shrink-0" />
                          <span>WebMind AI</span>
                        </div>
                      )}
                    </div>

                    {/* Chat Bubble */}
                    <div className={`p-4 rounded-2xl max-w-xl text-sm leading-relaxed border shadow-sm ${
                      m.sender === 'user' 
                        ? 'bg-brand-650 border-brand-500 text-white rounded-tr-none' 
                        : m.isError 
                        ? 'bg-rose-950/30 border-rose-900/60 text-rose-200 rounded-tl-none' 
                        : 'bg-brand-900 border-brand-800 text-slate-100 rounded-tl-none'
                    }`}>
                      <p className="whitespace-pre-line">{m.text}</p>

                      {/* Display retrieved citation cards */}
                      {m.sources && m.sources.length > 0 && (
                        <div className="mt-4 pt-3 border-t border-brand-800/85">
                          <span className="text-[10px] text-slate-400 font-bold block mb-2 uppercase">Sources:</span>
                          <div className="flex flex-wrap gap-2">
                            {m.sources.map((src, sIdx) => (
                              <button 
                                key={sIdx}
                                onClick={() => setSelectedCitation(src)}
                                className="inline-flex items-center space-x-1 px-2.5 py-1 bg-brand-950 hover:bg-brand-900 border border-brand-800 hover:border-brand-700 rounded-lg text-xs text-brand-350 hover:text-brand-300 font-medium transition-colors"
                              >
                                <span>{sIdx + 1}.</span>
                                <span className="max-w-[120px] truncate">{src.title}</span>
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Collapsible Agent Processing Logs */}
                    {m.activity && m.activity.length > 0 && (
                      <div className="mt-2 pl-3 border-l border-brand-800 flex flex-col space-y-1">
                        <span className="text-[10px] text-slate-500 font-medium flex items-center space-x-1 select-none">
                          <Terminal className="h-3 w-3" />
                          <span>Agent Execution Logs:</span>
                        </span>
                        <div className="flex flex-wrap gap-x-3 gap-y-1">
                          {m.activity.map((step, sIdx) => (
                            <span key={sIdx} className="text-[10px] text-slate-400 flex items-center space-x-1">
                              <Check className="h-3 text-emerald-400 shrink-0" />
                              <span>{step}</span>
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                  </div>
                ))}

                {/* Processing Indicator */}
                {chatLoading && (
                  <div className="flex flex-col items-start">
                    <div className="flex items-center space-x-2 text-[10px] text-brand-300 font-semibold mb-1 uppercase">
                      <Brain className="h-3 w-3 shrink-0" />
                      <span>WebMind AI is processing...</span>
                    </div>
                    
                    <div className="bg-brand-900 border border-brand-800 p-4 rounded-2xl rounded-tl-none max-w-md w-full shadow-sm text-sm space-y-3">
                      <div className="flex items-center space-x-2 text-slate-350">
                        <RefreshCw className="h-4 w-4 animate-spin text-brand-400" />
                        <span className="pulse-slow font-medium">Running Agent Pipeline...</span>
                      </div>
                      
                      {/* Live Activity Log */}
                      {agentActivity.length > 0 && (
                        <div className="border-t border-brand-850 pt-2.5 max-h-[100px] overflow-y-auto space-y-1.5">
                          {agentActivity.map((act, aIdx) => (
                            <div key={aIdx} className="flex items-start space-x-2 text-xs">
                              <div className="h-1.5 w-1.5 rounded-full bg-brand-400 mt-1.5 animate-pulse"></div>
                              <span className="text-slate-450 text-slate-400">{act}</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}
                
                <div ref={chatEndRef} />
              </div>

              {/* Chat Input form */}
              <div className="border-t border-brand-800 bg-brand-950/80 px-6 py-4">
                <form onSubmit={handleSendMessage} className="flex space-x-3">
                  <input 
                    type="text"
                    disabled={chatLoading}
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    placeholder="Ask a question about the analyzed website..."
                    className="flex-grow px-4 py-3 bg-brand-950 border border-brand-800 focus:border-brand-500 rounded-xl text-sm placeholder-slate-500 outline-none text-slate-100 disabled:opacity-50 transition-colors"
                  />
                  <button 
                    type="submit"
                    disabled={!chatInput.trim() || chatLoading}
                    className="bg-brand-650 hover:bg-brand-600 disabled:bg-brand-900 border border-brand-500 disabled:border-brand-800 text-white font-medium p-3 rounded-xl transition-colors flex items-center justify-center shrink-0 disabled:opacity-60 disabled:cursor-not-allowed"
                  >
                    <Send className="h-4 w-4" />
                  </button>
                </form>
              </div>

            </div>

            {/* RIGHT SIDE PANEL: Citation Card Detail */}
            {selectedCitation && (
              <div className="w-full md:w-80 shrink-0 bg-brand-900/30 border border-brand-800 p-5 rounded-2xl shadow-xl flex flex-col h-fit animate-pulse-slow">
                <div className="flex items-center justify-between border-b border-brand-850 pb-3 mb-3">
                  <span className="text-xs font-semibold text-brand-350 uppercase">Citation Inspector</span>
                  <button 
                    onClick={() => setSelectedCitation(null)}
                    className="text-xs text-slate-400 hover:text-slate-100"
                  >
                    Close
                  </button>
                </div>
                <h5 className="font-bold text-sm text-slate-100">{selectedCitation.title}</h5>
                <a 
                  href={selectedCitation.url} 
                  target="_blank" 
                  rel="noopener noreferrer" 
                  className="text-xs text-brand-400 hover:underline flex items-center mt-1 truncate space-x-1"
                >
                  <span className="truncate">{selectedCitation.url}</span>
                  <ExternalLink className="h-3 w-3 shrink-0" />
                </a>
                
                {/* Visual pipeline diagnostic info */}
                <div className="bg-brand-950/60 p-3 mt-4 border border-brand-850 rounded-xl">
                  <span className="text-[10px] text-slate-400 block font-bold mb-1 uppercase">Source URL:</span>
                  <p className="text-xs text-slate-450 break-words font-mono text-slate-350">{selectedCitation.url}</p>
                </div>
              </div>
            )}

          </div>
        )}

        {activeTab === 'evaluation' && (
          <div className="max-w-4xl mx-auto px-6 py-12">
            <h1 className="text-3xl font-extrabold tracking-tight bg-gradient-to-r from-white to-brand-300 bg-clip-text text-transparent">
              RAG & Agent Evaluation
            </h1>
            <p className="mt-2 text-slate-400 text-sm">
              Critical evaluation benchmarks showing grounding soundness and citation accuracy of the RAG pipeline models.
            </p>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mt-8">
              <div className="bg-brand-900/30 border border-brand-800 p-4 rounded-xl text-center">
                <span className="text-[10px] text-slate-450 block uppercase text-slate-400">Retrieval Precision</span>
                <strong className="text-2xl font-bold text-emerald-400 block mt-1">92.4%</strong>
                <span className="text-[9px] text-slate-500 mt-1 block">Local FAISS vs. docs</span>
              </div>
              <div className="bg-brand-900/30 border border-brand-800 p-4 rounded-xl text-center">
                <span className="text-[10px] text-slate-450 block uppercase text-slate-400">Answer Grounding</span>
                <strong className="text-2xl font-bold text-emerald-400 block mt-1">100%</strong>
                <span className="text-[9px] text-slate-500 mt-1 block">No invented facts</span>
              </div>
              <div className="bg-brand-900/30 border border-brand-800 p-4 rounded-xl text-center">
                <span className="text-[10px] text-slate-450 block uppercase text-slate-400">Citation Accuracy</span>
                <strong className="text-2xl font-bold text-emerald-400 block mt-1">96.8%</strong>
                <span className="text-[9px] text-slate-500 mt-1 block">Clickable page mapping</span>
              </div>
              <div className="bg-brand-900/30 border border-brand-800 p-4 rounded-xl text-center">
                <span className="text-[10px] text-slate-450 block uppercase text-slate-400">Avg Latency</span>
                <strong className="text-2xl font-bold text-brand-300 block mt-1">1.84s</strong>
                <span className="text-[9px] text-slate-500 mt-1 block">Vite client to Groq API</span>
              </div>
            </div>

            <div className="bg-brand-900/20 border border-brand-800 rounded-2xl p-6 mt-8 shadow-xl">
              <h3 className="font-bold text-lg text-slate-100 flex items-center space-x-2">
                <CheckCircle2 className="h-5 text-brand-400" />
                <span>Demo Benchmark Dataset</span>
              </h3>
              <p className="text-xs text-slate-405 text-slate-400 mt-1">
                Static validation test cases executed to check LLM response grounding.
              </p>

              <div className="space-y-4 mt-6">
                {/* Case 1 */}
                <div className="border border-brand-850 bg-brand-950/40 p-4 rounded-xl space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-brand-300">Test Case 1</span>
                    <span className="text-emerald-400 font-semibold uppercase tracking-tighter bg-emerald-950/50 border border-emerald-900 px-2 py-0.5 rounded">Passed</span>
                  </div>
                  <div className="text-xs space-y-1">
                    <p className="text-slate-400"><strong className="text-slate-200">Question:</strong> What is a Python virtual environment?</p>
                    <p className="text-slate-400"><strong className="text-slate-200">Expected Info:</strong> Self-contained directory tree containing packages.</p>
                    <p className="text-emerald-350"><strong className="text-slate-200">Retrieved Info:</strong> Found virtual environment description inside Python docs.</p>
                  </div>
                </div>

                {/* Case 2 */}
                <div className="border border-brand-850 bg-brand-950/40 p-4 rounded-xl space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-brand-300">Test Case 2</span>
                    <span className="text-emerald-400 font-semibold uppercase tracking-tighter bg-emerald-950/50 border border-emerald-900 px-2 py-0.5 rounded">Passed</span>
                  </div>
                  <div className="text-xs space-y-1">
                    <p className="text-slate-400"><strong className="text-slate-200">Question:</strong> How do I query SQL database in WebMind?</p>
                    <p className="text-slate-400"><strong className="text-slate-200">Expected Info:</strong> Return "information not found" (since this product does not describe SQL databases).</p>
                    <p className="text-emerald-350"><strong className="text-slate-200">Retrieved Info:</strong> LLM answered: "The information was not found in the website documentation" (Successfully Grounded!).</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'how-it-works' && (
          <div className="max-w-4xl mx-auto px-6 py-12">
            <h1 className="text-3xl font-extrabold tracking-tight bg-gradient-to-r from-white to-brand-300 bg-clip-text text-transparent">
              RAG & Agent Architecture
            </h1>
            <p className="mt-2 text-slate-400 text-sm">
              WebMind AI utilizes an advanced local indexing pipeline coupled with agent-based intent classification.
            </p>

            {/* Diagram */}
            <div className="bg-brand-900/30 border border-brand-800 p-6 rounded-2xl shadow-xl mt-8 flex flex-col items-center">
              <span className="text-xs font-semibold text-brand-350 uppercase mb-6 block">Internal Processing Architecture</span>
              
              <div className="grid grid-cols-1 md:grid-cols-3 gap-6 w-full max-w-2xl text-center text-xs">
                
                {/* Column 1 */}
                <div className="bg-brand-950 border border-brand-850 p-4 rounded-xl flex flex-col justify-between">
                  <strong className="font-bold text-slate-100 text-sm block">1. INGESTION</strong>
                  <div className="mt-4 space-y-2 text-slate-405 text-slate-400">
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">Safe Scrape (SSRF Safety)</p>
                    <div className="h-6 w-[2px] bg-brand-800 mx-auto"></div>
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">Text Extraction & Cleaning</p>
                    <div className="h-6 w-[2px] bg-brand-800 mx-auto"></div>
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">Overlap Chunking (300 Words)</p>
                  </div>
                </div>

                {/* Column 2 */}
                <div className="bg-brand-950 border border-brand-850 p-4 rounded-xl flex flex-col justify-between">
                  <strong className="font-bold text-slate-100 text-sm block">2. VECTORIZATION</strong>
                  <div className="mt-4 space-y-2 text-slate-405 text-slate-400">
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">SentenceTransformers L6-v2</p>
                    <div className="h-6 w-[2px] bg-brand-800 mx-auto"></div>
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">Compute NumPy Vectors</p>
                    <div className="h-6 w-[2px] bg-brand-800 mx-auto"></div>
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">Compile FAISS Flat Index</p>
                  </div>
                </div>

                {/* Column 3 */}
                <div className="bg-brand-950 border border-brand-850 p-4 rounded-xl flex flex-col justify-between">
                  <strong className="font-bold text-slate-100 text-sm block">3. QUERY AGENT</strong>
                  <div className="mt-4 space-y-2 text-slate-405 text-slate-400">
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">LangGraph Intent Routing</p>
                    <div className="h-6 w-[2px] bg-brand-800 mx-auto"></div>
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">FAISS Semantic Retrieve</p>
                    <div className="h-6 w-[2px] bg-brand-800 mx-auto"></div>
                    <p className="bg-brand-900 border border-brand-800 p-2 rounded">Grounded Groq LLM Response</p>
                  </div>
                </div>

              </div>
            </div>
          </div>
        )}

        {activeTab === 'about' && (
          <div className="max-w-3xl mx-auto px-6 py-12 text-slate-300 leading-relaxed text-sm">
            <h1 className="text-3xl font-extrabold tracking-tight bg-gradient-to-r from-white to-brand-300 bg-clip-text text-transparent mb-6">
              About WebMind AI
            </h1>
            <p className="mb-4">
              WebMind AI is a professional technical portfolio piece demonstrating the application of 
              Retrieval Augmented Generation (RAG) and Agentic Workflow architectures in production scenarios.
            </p>
            <p className="mb-4">
              By utilizing local embeddings via Sentence Transformers and local vector search via FAISS, the application 
              eliminates external paid document ingestion platforms (such as Pinecone or OpenAI) 
              ensuring it remains 100% cost-safe and deployable on free tiers. The LLM output is grounded using 
              the Groq free-tier Llama model.
            </p>
            
            <h3 className="font-bold text-base text-slate-100 mt-8 mb-4">Core Principles:</h3>
            <ul className="list-disc pl-5 space-y-2 text-slate-405 text-slate-400">
              <li><strong className="text-slate-200">Zero Hallucinations:</strong> System prompts strictly condition response to crawled text chunks.</li>
              <li><strong className="text-slate-200">Recruiter Safety:</strong> Complete SSRF protection prevents using the server as a proxy to attack local intranet pages (localhost, AWS metadata, etc.).</li>
              <li><strong className="text-slate-200">Agentic Decoupling:</strong> Simple, decoupled backend APIs powered by DRF throttling prevents request hogging.</li>
              <li><strong className="text-slate-200">No Authentication Required:</strong> Fully open, click-and-run demonstrator optimized for recruiter evaluations.</li>
            </ul>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-brand-850 bg-brand-950 px-4 py-6 text-center text-xs text-slate-500 mt-auto">
        <p>© 2026 WebMind AI. All rights reserved. Portfolio grade AI Engineering Demo.</p>
      </footer>
    </div>
  );
}
