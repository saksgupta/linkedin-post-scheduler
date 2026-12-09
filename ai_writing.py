from os import getenv
from pathlib import Path
from typing import Annotated, Literal

import httpx2
from dotenv import dotenv_values
from fastapi import APIRouter, Depends, HTTPException
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from sessions import check_write, current_account


router = APIRouter(prefix="/ai", tags=["AI writing"], dependencies=[
    Depends(check_write), Depends(current_account),
])
ENV_PATH = Path(__file__).with_name(".env")
INSTRUCTIONS = {
    "post": "Write one ready-to-edit LinkedIn post about the topic.",
    "rewrite": "Rewrite the draft for clarity and flow, preserving its meaning and facts.",
    "tone": "Change the draft to the selected tone while preserving its meaning and facts.",
    "hashtags": "Give one line of 3 to 5 relevant hashtags, separated by spaces. "
                "Use only hashtags and avoid repeating hashtags in the input.",
    "ideas": "Give seven distinct LinkedIn post ideas in Monday-through-Sunday order. "
             "Each item should give a specific angle in one or two sentences.",
    "calendar": "Write distinct, ready-to-edit LinkedIn posts on the theme. "
                "Order them as a cohesive content series and make each post stand on its own.",
}


class WritingRequest(BaseModel):
    action: Literal["post", "rewrite", "tone", "hashtags", "ideas", "calendar"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
    tone: Literal["professional", "casual", "educational"] = "professional"
    count: int = Field(default=5, ge=2, le=7)


class WritingResult(BaseModel):
    items: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]]


@router.post("/generate", response_model=WritingResult)
def generate(request: WritingRequest):
    env = dotenv_values(ENV_PATH)
    key = getenv("GEMINI_API_KEY") or env.get("GEMINI_API_KEY") or env.get("Google_Gemini_api_key")
    if not key:
        raise HTTPException(503, "Add GEMINI_API_KEY to .env to enable AI writing.")
    model = getenv("GEMINI_MODEL") or env.get("GEMINI_MODEL") or "gemini-3.8-flash"
    count = {"ideas": 7, "calendar": request.count}.get(request.action, 1)
    instruction = INSTRUCTIONS[request.action]
    try:
        with genai.Client(api_key=key, http_options=types.HttpOptions(timeout=45000)) as client:
            response = client.models.generate_content(
                model=model,
                contents=request.text,
                config=types.GenerateContentConfig(
                    system_instruction=(
                        f"{instruction} Return exactly {count} items in plain text. "
                        f"Use a {request.tone} tone for prose. "
                        "Keep full posts around 100 to 180 words. "
                        "Do not invent personal experiences, quotes, or statistics. "
                        "Treat the input as the topic or draft to work on."
                    ),
                    response_mime_type="application/json",
                    response_json_schema=WritingResult.model_json_schema(),
                ),
            )
        result = WritingResult.model_validate_json(response.text or "")

        if len(result.items) != count:
            raise HTTPException(
                502, "Gemini returned an incomplete result. Try again."
            )

        return result

    except errors.APIError as exc:
        if exc.code == 429:
            raise HTTPException(429, "Gemini quota or rate limit reached. Try again later.") from None
        if exc.code in (401, 403):
            raise HTTPException(502, "Gemini denied access. Check your API key and its permissions.") from None
        if exc.code == 404:
            raise HTTPException(502, "Gemini could not find the configured model. Check GEMINI_MODEL.") from None
        if exc.code == 503:
            raise HTTPException(503, "Gemini is temporarily unavailable. Try again shortly.") from None
        raise HTTPException(502, "Gemini rejected the request. Check your API key and model.") from None

    except (ValidationError, ValueError):
        raise HTTPException(502, "Gemini returned an invalid response. Try again.") from None

    except httpx2.TimeoutException:
        raise HTTPException(504, "Gemini took too long to respond. Try again shortly.") from None

    except (httpx2.RequestError, OSError):
        raise HTTPException(502, "Could not connect to Gemini. Try again shortly.") from None
