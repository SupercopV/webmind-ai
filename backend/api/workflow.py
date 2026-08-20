import os
import logging
from typing import TypedDict, List, Dict, Any
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END

logger = logging.getLogger(__name__)

class AgentState(TypedDict):
    analysis_id: str
    question: str
    need_search: bool
    context: str
    answer: str
    sources: List[Dict[str, Any]]
    activity: List[str]

def select_model():
    """
    Instantiates ChatGroq if GROQ_API_KEY environment variable is configured.
    Otherwise raises ValueError.
    """
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "gsk_your_groq_api_key_goes_here":
        raise ValueError("Groq API key is not configured.")
    
    model_name = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant").strip()
    return ChatGroq(
        groq_api_key=api_key,
        model_name=model_name,
        temperature=0.1
    )

def analyze_node(state: AgentState) -> dict:
    """
    Node 1: Analyze user question. Checks intent to decide if semantic search is required.
    """
    activity = list(state.get("activity", []))
    activity.append("Understanding question")
    
    question = state.get("question", "")
    
    try:
        llm = select_model()
        routing_prompt = (
            "You are a routing classification agent.\n"
            "Analyze the user's question and determine if answering it requires lookup/search of content, "
            "facts, or technical concepts from a webpage or site documentation. "
            "Examples of queries needing search: specific definitions, explanations, how-tos, features, requirements.\n"
            "Examples of queries NOT needing search: simple greetings ('hello', 'hi'), conversational banter, irrelevant off-topic statements.\n"
            "Answer with exactly either 'YES' or 'NO' and nothing else.\n\n"
            f"User Question: {question}"
        )
        response = llm.invoke(routing_prompt)
        res_text = response.content.strip().upper()
        need_search = "YES" in res_text
    except Exception as e:
        exc_class = e.__class__.__name__
        exc_msg = str(e)
        status_code = getattr(e, "status_code", None)
        body = getattr(e, "body", None)
        model_name = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant").strip()
        logger.error(
            f"[WebMind] Groq generation failing in analyze_node. Class: {exc_class}. "
            f"Message: {exc_msg}. Status Code: {status_code}. "
            f"Error Body: {body}. Model: {model_name}."
        )
        raise e

    activity.append(f"Routing analysis complete. Website search required: {'Yes' if need_search else 'No'}")
    return {
        "activity": activity,
        "need_search": need_search
    }

def search_node(state: AgentState) -> dict:
    """
    Node 2: Retrieve relevant content chunks from local FAISS index.
    """
    activity = list(state.get("activity", []))
    activity.append("Searching knowledge base")
    
    analysis_id = state.get("analysis_id")
    question = state.get("question")
    
    from api.storage import FAISSVectorStore
    try:
        results = FAISSVectorStore.search(analysis_id, question, k=4)
    except FileNotFoundError as e:
        raise e
    except Exception as e:
        logger.error(f"FAISS search failing: {e}")
        raise ValueError("Failed to retrieve matching documents from WebMind local vector store.")
        
    formatted_context = ""
    sources = []
    
    for i, res in enumerate(results):
        formatted_context += f"Source Chunk [{i+1}] (From: {res['title']} - URL: {res['source_url']}):\n{res['text']}\n\n"
        sources.append({
            'title': res['title'],
            'url': res['source_url']
        })
        
    # Deduplicate sources preserving order
    seen = set()
    unique_sources = []
    for s in sources:
        tup = (s['title'], s['url'])
        if tup not in seen:
            seen.add(tup)
            unique_sources.append(s)
            
    activity.append(f"Retrieved {len(unique_sources)} relevant source links")
    return {
        "activity": activity,
        "context": formatted_context,
        "sources": unique_sources
    }

def generate_node(state: AgentState) -> dict:
    """
    Node 3: Generate the final grounded response using the context.
    """
    activity = list(state.get("activity", []))
    activity.append("Generating grounded answer")
    
    context = state.get("context", "")
    question = state.get("question", "")
    
    try:
        llm = select_model()
        if context:
            grounding_prompt = (
                "You are WebMind AI, a website research assistant.\n"
                "Answer the user's question using ONLY the provided retrieved website context.\n"
                "If the context does not contain enough information, clearly say that the information was not found in the analyzed website.\n"
                "Do not invent facts, fabricate links, or make up code snippets. Keep answers concise, accurate and formatted nicely in markdown.\n"
                "Never claim that you found information that is not present in the provided context.\n\n"
                f"Retrieved Context:\n{context}\n\n"
                f"Question: {question}"
            )
        else:
            grounding_prompt = (
                "You are WebMind AI, a website research assistant.\n"
                "Answer the user's greeting or conversational question friendly and concisely. "
                "Remind them that they can ask questions about the analyzed website content.\n\n"
                f"Question: {question}"
            )
            
        response = llm.invoke(grounding_prompt)
        answer = response.content
    except Exception as e:
        exc_class = e.__class__.__name__
        exc_msg = str(e)
        status_code = getattr(e, "status_code", None)
        body = getattr(e, "body", None)
        model_name = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant").strip()
        logger.error(
            f"[WebMind] Groq generation failing in generate_node. Class: {exc_class}. "
            f"Message: {exc_msg}. Status Code: {status_code}. "
            f"Error Body: {body}. Model: {model_name}."
        )
        raise e
        
    activity.append("Response generated successfully")
    return {
        "activity": activity,
        "answer": answer
    }

# Build StateGraph
workflow = StateGraph(AgentState)

# Add Nodes
workflow.add_node("analyze_question", analyze_node)
workflow.add_node("search_knowledge_base", search_node)
workflow.add_node("generate_answer", generate_node)

# Set Entry Point
workflow.set_entry_point("analyze_question")

# Decide routing
def router(state: AgentState):
    if state.get("need_search", True):
        return "search_knowledge_base"
    return "generate_answer"

# Add Conditional Edges
workflow.add_conditional_edges(
    "analyze_question",
    router,
    {
        "search_knowledge_base": "search_knowledge_base",
        "generate_answer": "generate_answer"
    }
)

# Connect nodes
workflow.add_edge("search_knowledge_base", "generate_answer")
workflow.add_edge("generate_answer", END)

# Compile LangGraph app
agent_executor = workflow.compile()

def run_agent(analysis_id: str, question: str) -> dict:
    """
    Executes the complied LangGraph workflow for a question.
    """
    initial_state = {
        "analysis_id": str(analysis_id),
        "question": question,
        "need_search": True,
        "context": "",
        "answer": "",
        "sources": [],
        "activity": []
    }
    
    # Run graph synchronously
    try:
        final_state = agent_executor.invoke(initial_state)
        return {
            "success": True,
            "answer": final_state.get("answer", ""),
            "sources": final_state.get("sources", []),
            "activity": final_state.get("activity", [])
        }
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Workflow execution failure: {error_msg}")
        return {
            "success": False,
            "error": error_msg,
            "activity": initial_state["activity"] + [f"Failed: {error_msg}"]
        }
