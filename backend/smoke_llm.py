"""Live smoke test for the configured LLM provider.

Usage (from the `backend` directory, in a shell where GROQ_API_KEY is set):

    .\\.venv\\Scripts\\python.exe smoke_llm.py

The script prints the model, token usage, and the raw reply. It does not touch
the database, conversations, or the agent graph.
"""

import asyncio

from app.ai.providers import GroqLLMProvider
from app.core.config import get_settings


async def main() -> None:
    settings = get_settings()
    provider = GroqLLMProvider(
        api_key=settings.require_groq_key(),
        default_model=settings.llm_default_model,
    )
    response = await provider.generate(
        [{"role": "user", "content": "Reply with exactly OK"}],
        model=settings.llm_default_model,
        temperature=0.0,
        max_tokens=16,
    )
    print(f"model={response.model}")
    print(f"tokens={response.tokens}")
    print(f"content={response.content!r}")


if __name__ == "__main__":
    asyncio.run(main())
