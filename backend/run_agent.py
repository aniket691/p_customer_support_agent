"""Run one agent turn from the command line (M2a).

Usage (from the `backend` directory):

    .\\.venv\\Scripts\\python.exe run_agent.py "My order is late"
    .\\.venv\\Scripts\\python.exe run_agent.py --stub "My order is late"

`--stub` uses a deterministic offline provider so the graph can be exercised
without an API key. The live mode uses the configured Groq provider.
"""

from __future__ import annotations

import argparse
import asyncio

from app.ai.providers import GroqLLMProvider, LLMProvider, LLMResponse
from app.ai.schemas import IntentResult, PlanResult, PlanStep, VerificationResult
from app.ai.workflow import build_workflow, initial_state
from app.core.config import get_settings


class OfflineStubLLM:
    """Deterministic provider used to verify graph wiring without a network call."""

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        return LLMResponse(
            content="[stub] Your request has been received and is being reviewed.",
            model=model or "stub",
        )

    async def generate_structured(
        self,
        messages: list[dict[str, str]],
        schema: type,
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ):
        if schema is IntentResult:
            return IntentResult(
                intent="order_status",
                goal="Find out where the order is",
                needs_human=False,
                confidence=0.9,
            )
        if schema is PlanResult:
            return PlanResult(
                steps=[PlanStep(action="respond", description="Answer the customer")],
                needs_retrieval=False,
            )
        if schema is VerificationResult:
            return VerificationResult(
                passed=True,
                resolved=True,
                confidence=0.9,
                issues=[],
            )
        raise TypeError(f"Unsupported schema: {schema!r}")


def _provider(stub: bool) -> LLMProvider:
    if stub:
        return OfflineStubLLM()
    settings = get_settings()
    return GroqLLMProvider(
        api_key=settings.require_groq_key(),
        default_model=settings.llm_default_model,
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run one agent turn.")
    parser.add_argument("message", help="Customer message")
    parser.add_argument(
        "--stub",
        action="store_true",
        help="Use a deterministic offline provider instead of Groq",
    )
    args = parser.parse_args()

    settings = get_settings()
    workflow = build_workflow(_provider(args.stub))
    result = await workflow.ainvoke(
        initial_state(
            args.message,
            llm_model=settings.llm_default_model,
            temperature=0.2,
            max_tokens=512,
        ),
        config={"recursion_limit": 20},
    )

    print("--- trace ---")
    for line in result.get("trace", []):
        print(f"  {line}")
    print("--- result ---")
    print(f"  status={result.get('status')}")
    print(f"  intent={result.get('intent')}")
    print(f"  plan={result.get('plan')}")
    print(f"  verification={result.get('verification')}")
    print(f"  final={result.get('final_response')!r}")


if __name__ == "__main__":
    asyncio.run(main())
