import json
from typing import Any, Dict, List, Optional

import httpx
from pydantic import BaseModel

from app.core.config import settings


class AIAnalysisRequest(BaseModel):
    symbol: str
    signal_type: str
    evidence: Dict[str, Any]
    market_context: Optional[Dict[str, Any]] = None


class AIAnalysisResponse(BaseModel):
    thesis: str
    confidence: float
    recommendation: str  # e.g., "CONFIRM", "CAUTION", "REJECT"
    risks: List[str] = []
    metadata: Dict[str, Any] = {}


class ModelGateway:
    def __init__(self):
        self.provider = settings.MODEL_PROVIDER
        self.base_url = settings.MODEL_BASE_URL
        self.api_key = settings.MODEL_API_KEY
        self.model_name = settings.MODEL_NAME
        self.timeout = settings.MODEL_TIMEOUT_SECONDS

    async def analyze_signal(self, request: AIAnalysisRequest) -> Optional[AIAnalysisResponse]:
        if self.provider == "none":
            return None

        # Simple OpenAI-compatible call
        payload = {
            "model": self.model_name,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a professional trading analyst. "
                        "Analyze the provided signal evidence and give a structured thesis."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Analyze this {request.signal_type} signal for {request.symbol}. "
                        f"Evidence: {json.dumps(request.evidence)}"
                    ),
                },
            ],
            "response_format": {"type": "json_object"},
        }

        headers = {"Authorization": f"Bearer {self.api_key}"}

        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                result = json.loads(content)
                return AIAnalysisResponse(**result)
            except Exception as e:
                # Log error and return None (advisory layer must not block trading)
                print(f"AI Model Gateway Error: {e}")
                return None
