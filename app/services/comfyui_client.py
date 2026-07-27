"""
Real image generation via a deployed ComfyUI instance, using the API-format
workflow exported from the ComfyUI UI (Workflow menu -> Export (API)).

To wire this in:
1. Export your Img2Img+upscale workflow as API format from ComfyUI's UI,
   save it as app/comfyui_workflow_api.json (see WORKFLOW_JSON_PATH below).
2. Set COMFYUI_BASE_URL to your public tunnel URL (no trailing slash),
   e.g. https://xxxx.trycloudflare.com
3. Update NODE_IDS below to match the node IDs in YOUR exported JSON
   (open the JSON file and find the numeric keys for each node -- they're
   assigned by ComfyUI when you build the graph, so they WILL differ from
   this example).
4. In main.py, swap the import:
     from .services.image_gen import generate_image
   for:
     from .services.comfyui_client import generate_image
"""

import os
import time
import json
import uuid
import logging
import requests
from requests.adapters import HTTPAdapter, Retry

logger = logging.getLogger("glitrai.comfyui")

def get_comfyui_url() -> str:
    return os.getenv("COMFYUI_BASE_URL", "").rstrip("/")

def get_workflow_json_path() -> str:
    candidates = [
        os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "comfyui_workflow_api.json")),
        os.path.normpath(os.path.join(os.getcwd(), "app", "comfyui_workflow_api.json")),
        os.path.normpath(os.path.join(os.getcwd(), "comfyui_workflow_api.json")),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(f"comfyui_workflow_api.json not found in any expected paths: {candidates}")


# Free tunnels (ngrok, cloudflare quick tunnels) sometimes drop a connection
# mid-request on slow/long-running calls. A session with retries absorbs
# those transient blips instead of failing the whole job.
_session = requests.Session()
_retries = Retry(total=5, backoff_factor=1.5, status_forcelist=[502, 503, 504])
_session.mount("https://", HTTPAdapter(max_retries=_retries))
_session.mount("http://", HTTPAdapter(max_retries=_retries))

# Map these to the actual node IDs in your exported workflow_api.json.
# Open the file and find which numeric key corresponds to each node --
# e.g. search for "class_type": "CLIPTextEncode" and note whether it's
# your positive or negative box based on its current "text" value.
NODE_IDS = {
    "positive_prompt": "2",     # CLIPTextEncode (positive)
    "negative_prompt": "3",     # CLIPTextEncode (negative)
    "load_image": "1",          # LoadImage
    "save_image": "5",          # SaveImage (used to find the output filename)
}


def _upload_reference_image(local_path: str) -> str:
    """Uploads a local image file to ComfyUI's /upload/image endpoint.
    Returns the filename ComfyUI will use to find it (for the LoadImage node).
    """
    url = get_comfyui_url()
    logger.info(f"  Uploading reference image: {local_path} to {url}")
    with open(local_path, "rb") as f:
        resp = _session.post(
            f"{url}/upload/image",
            files={"image": (os.path.basename(local_path), f)},
            data={"overwrite": "true"},
            timeout=30,
        )
    resp.raise_for_status()
    name = resp.json()["name"]
    logger.info(f"  Upload complete → ComfyUI filename: {name}")
    return name


def _queue_prompt(workflow: dict, client_id: str) -> str:
    url = get_comfyui_url()
    logger.info(f"  Queuing prompt to ComfyUI (client_id={client_id[:8]}...) at {url}")
    resp = _session.post(
        f"{url}/prompt",
        json={"prompt": workflow, "client_id": client_id},
        timeout=30,
    )
    resp.raise_for_status()
    prompt_id = resp.json()["prompt_id"]
    logger.info(f"  Queued → prompt_id: {prompt_id}")
    return prompt_id


def _wait_for_result(prompt_id: str, timeout_s: int = 1200) -> dict:
    """Polls /history every few seconds. Fails fast if ComfyUI reports an execution error."""
    url = get_comfyui_url()
    start = time.time()
    consecutive_errors = 0
    poll_count = 0
    logger.info(f"  Polling /history for prompt_id={prompt_id} at {url} (timeout={timeout_s}s)...")
    while time.time() - start < timeout_s:
        try:
            resp = _session.get(f"{url}/history/{prompt_id}", timeout=20)
            resp.raise_for_status()
            history = resp.json()
            consecutive_errors = 0
            poll_count += 1

            if prompt_id in history:
                entry = history[prompt_id]
                status_info = entry.get("status", {})
                # Check for ComfyUI execution errors (e.g. missing checkpoint, OOM, custom node error)
                if status_info.get("status_str") == "error":
                    messages = status_info.get("messages", [])
                    error_msg = f"ComfyUI execution error: {messages}"
                    logger.error(f"  ❌ {error_msg}")
                    raise RuntimeError(error_msg)

                elapsed = time.time() - start
                logger.info(f"  Result ready after {poll_count} polls ({elapsed:.1f}s)")
                return entry
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            consecutive_errors += 1
            logger.warning(f"  Poll error #{consecutive_errors}: {type(e).__name__}")
            if consecutive_errors >= 8:
                logger.error(f"  8 consecutive poll failures — giving up")
                raise
        time.sleep(3)
    raise TimeoutError(f"ComfyUI job did not complete in time (timeout {timeout_s // 60} minutes)")


def generate_image(prompt: str, reference_image_path: str | None = None) -> str:
    """
    Drop-in replacement for services/image_gen.py's generate_image.
    Calls a real deployed ComfyUI instance instead of drawing a placeholder.
    Returns a local path under /static that the frontend can load.
    """
    comfyui_url = get_comfyui_url()
    if not comfyui_url:
        raise RuntimeError("COMFYUI_BASE_URL is not set")

    workflow_path = get_workflow_json_path()
    with open(workflow_path, "r", encoding="utf-8") as f:
        workflow = json.load(f)

    # Inject the Gemini-generated prompt into the positive CLIP node
    workflow[NODE_IDS["positive_prompt"]]["inputs"]["text"] = prompt

    # Upload and wire in the reference image, if provided
    if reference_image_path:
        local_path = os.path.normpath(os.path.join(
            os.path.dirname(__file__), "..", "static",
            reference_image_path.replace("/static/", "")
        ))
        uploaded_name = _upload_reference_image(local_path)
        workflow[NODE_IDS["load_image"]]["inputs"]["image"] = uploaded_name

    client_id = str(uuid.uuid4())
    prompt_id = _queue_prompt(workflow, client_id)
    result = _wait_for_result(prompt_id)

    # Find the output image info dynamically across outputs
    outputs_dict = result.get("outputs", {})
    images_list = None

    # First check specified save_image node ID
    save_id = NODE_IDS["save_image"]
    if save_id in outputs_dict and "images" in outputs_dict[save_id]:
        images_list = outputs_dict[save_id]["images"]
    else:
        # Search all node outputs for an image
        for node_id, node_out in outputs_dict.items():
            if "images" in node_out and len(node_out["images"]) > 0:
                images_list = node_out["images"]
                logger.info(f"  Found output images in node ID '{node_id}'")
                break

    if not images_list:
        raise RuntimeError(f"No image outputs found in ComfyUI history for prompt_id={prompt_id}. Full history outputs: {outputs_dict}")

    outputs = images_list[0]
    filename = outputs["filename"]
    subfolder = outputs.get("subfolder", "")
    img_type = outputs.get("type", "output")

    view_url = f"{comfyui_url}/view?filename={filename}&subfolder={subfolder}&type={img_type}"
    img_resp = _session.get(view_url, timeout=60)
    img_resp.raise_for_status()

    results_dir = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "static", "results"))
    os.makedirs(results_dir, exist_ok=True)
    out_filename = f"{uuid.uuid4().hex}.png"
    out_path = os.path.join(results_dir, out_filename)
    with open(out_path, "wb") as f:
        f.write(img_resp.content)

    return f"/static/results/{out_filename}"
