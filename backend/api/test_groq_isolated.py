import os
import sys
from dotenv import load_dotenv

# Ensure backend root is in search path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_groq import ChatGroq

def test_groq():
    load_dotenv()
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    print("Loaded GROQ_API_KEY is present:", bool(api_key))
    if not api_key or api_key == "gsk_your_groq_api_key_goes_here":
        print("ERROR: GROQ_API_KEY is not configured or is the default placeholder.")
        sys.exit(1)
        
    model_name = os.environ.get("GROQ_MODEL", "llama3-8b-8192").strip()
    print(f"Initializing ChatGroq with model Name: {model_name}")
    try:
        llm = ChatGroq(
            groq_api_key=api_key,
            model_name=model_name,
            temperature=0.1
        )
        response = llm.invoke("Hello, type 'OK' if you can read this.")
        print("Success! Groq Response:", response.content)
    except Exception as e:
        print("FAILED: Groq call raised error:", str(e))
        sys.exit(1)

if __name__ == "__main__":
    test_groq()
