"""All tunable settings in one place, read from environment variables."""
import os
from datetime import timedelta, timezone

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./twiggy.db")
SIM_STEP_SECONDS = int(os.getenv("SIM_STEP_SECONDS", "60"))  # time spent in each order status

IST = timezone(timedelta(hours=5, minutes=30))
CONFIRMATION_TTL = timedelta(minutes=10)
TOKEN_TTL = timedelta(days=90)
LARGE_ORDER_LIMIT = 2000  # rupees; above this the user is asked a second time
AVG_SPEED_KMPH = 25       # used to turn distance into travel minutes
MAX_QUANTITY = 50

# Genie agent. Any OpenAI-compatible chat API with tool calling works (Gemini, Groq, OpenRouter).
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.8-flash")
# "low" keeps replies fast. Set it to an empty string for models that reject the setting.
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "low")
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
MCP_URL = os.getenv("MCP_URL", f"http://127.0.0.1:{os.getenv('PORT', '8000')}/mcp")
