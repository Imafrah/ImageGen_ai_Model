import os
import textwrap
from uuid import uuid4
from PIL import Image, ImageDraw, ImageFont

RESULTS_DIR = os.path.join(os.path.dirname(__file__), "..", "static", "results")
os.makedirs(RESULTS_DIR, exist_ok=True)


def generate_image(prompt: str, reference_image_path: str | None = None) -> str:
    """
    Mock image generator. Not graded per the assignment brief -- this stands
    in for a real call to a text-to-image model (or a deployed ComfyUI
    instance, see services/comfyui_client.py for that swap-in).

    Produces a placeholder image with the prompt text rendered on it and
    returns a path relative to /static that the frontend can load.
    """
    width, height = 768, 768
    img = Image.new("RGB", (width, height), color=(235, 228, 214))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
        font_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
    except Exception:
        font = ImageFont.load_default()
        font_small = font

    draw.rectangle([20, 20, width - 20, height - 20], outline=(120, 100, 80), width=3)
    draw.text((40, 40), "MOCK GENERATED IMAGE", fill=(90, 70, 50), font=font)

    wrapped = textwrap.wrap(prompt, width=42)
    y = 100
    for line in wrapped:
        draw.text((40, y), line, fill=(40, 40, 40), font=font_small)
        y += 24

    results_dir = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "static", "results"))
    os.makedirs(results_dir, exist_ok=True)
    filename = f"{uuid4().hex}.png"
    out_path = os.path.join(results_dir, filename)
    img.save(out_path)

    return f"/static/results/{filename}"
