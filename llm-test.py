
import os
from dotenv import load_dotenv
from openai import OpenAI

# Load environment variables
load_dotenv()

# Read configuration
API_KEY = os.getenv("LLM_API_KEY")
BASE_URL = os.getenv("LLM_BASE_URL")
MODEL = os.getenv("LLM_MODEL")

# Validate configuration
if not all([API_KEY, BASE_URL, MODEL]):
    raise ValueError("Missing NVIDIA configuration in .env file")

# Initialize client
client = OpenAI(
    base_url=BASE_URL,
    api_key=API_KEY
)

# Generate response
completion = client.chat.completions.create(
    model=MODEL,
    messages=[
        {
            "role": "user",
            "content": "Hi, Introduce yourself."
        }
    ],
    temperature=1,
    top_p=0.95,
    max_tokens=16384,
    extra_body={
        "chat_template_kwargs": {
            "enable_thinking": True
        },
        "reasoning_budget": 16384
    },
    stream=True
)

# Stream response
for chunk in completion:

    if not chunk.choices:
        continue

    delta = chunk.choices[0].delta

    reasoning = getattr(delta, "reasoning_content", None)

    if reasoning:
        print(reasoning, end="", flush=True)

    if delta.content is not None:
        print(delta.content, end="", flush=True)

print("\n")
