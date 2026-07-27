import os
import requests

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.5-flash:generateContent?key={key}"
)


def generate_image_prompt(product_name: str, description: str) -> str:
    """
    Turns product info into a good image-generation prompt using Gemini.
    Falls back to a simple templated prompt if no API key is set or the
    call fails, so the pipeline never blocks on this step.
    """
    system_instruction = (
        "You are a creative director writing prompts for a text-to-image model. "
        "Given a product name and description, write ONE vivid, concrete image "
        "generation prompt (max 60 words) describing a lifestyle/product shot: "
        "lighting, setting, composition, mood. Return ONLY the prompt text, "
        "no preamble, no quotes."
    )
    user_text = f"Product: {product_name}\nDescription: {description}"

    if not GEMINI_API_KEY:
        return _fallback_prompt(product_name, description)

    try:
        resp = requests.post(
            GEMINI_URL.format(key=GEMINI_API_KEY),
            json={
                "system_instruction": {"parts": [{"text": system_instruction}]},
                "contents": [{"parts": [{"text": user_text}]}],
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        return text if text else _fallback_prompt(product_name, description)
    except Exception:
        return _fallback_prompt(product_name, description)


def _fallback_prompt(product_name: str, description: str) -> str:
    return (
        f"A professional lifestyle product photo of {product_name}. "
        f"{description} Soft natural daylight, warm neutral background, "
        f"shallow depth of field, editorial commercial photography style."
    )
