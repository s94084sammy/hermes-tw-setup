#!/usr/bin/env python3
"""Agnes AI 免費生圖 — txt2img + img2img

Usage:
  python3 generate.py "prompt" [--image URL ...] [--image-file PATH ...] [--size WxH] [--model NAME] [--outdir DIR]

Notes:
  - --image accepts public HTTPS URL(s) or data:image/...;base64,... URI(s)
  - --image-file converts local files to Data URI Base64 before calling Agnes
  - API key is read from AGNES_API_KEY or the active Hermes home .env; never print it
"""

import argparse
import base64
import json
import mimetypes
import os
import tempfile
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = "https://apihub.agnes-ai.com"
ENDPOINT = f"{BASE_URL}/v1/images/generations"
DEFAULT_MODEL = "agnes-image-2.1-flash"
DEFAULT_SIZE = "1024x768"
DEFAULT_OUTDIR = os.path.join(tempfile.gettempdir(), "agnes-output")


PLACEHOLDER_KEYS = {"", "your-key", "your_api_key", "sk-xxx", "changeme", "TODO"}


def _usable_key(val: str) -> bool:
    v = (val or "").strip().strip('"').strip("'")
    return bool(v) and v.lower() not in PLACEHOLDER_KEYS


def get_api_key():
    key = os.environ.get("AGNES_API_KEY", "").strip()
    if _usable_key(key):
        return key

    env_paths = []
    hh = os.environ.get("HERMES_HOME", "").strip()
    isolated = os.environ.get("HERMES_TW_ISOLATED", "").strip().lower() in ("1", "true", "yes")
    if hh:
        env_paths.append(Path(hh).expanduser() / ".env")
    if not isolated:
        env_paths.append(Path.home() / ".hermes" / ".env")
    for p in env_paths:
        if not p.exists():
            continue
        for line in p.read_text(errors="ignore").splitlines():
            if line.startswith("AGNES_API_KEY="):
                val = line.split("=", 1)[1].strip()
                if _usable_key(val):
                    return val.strip('"').strip("'")
    raise RuntimeError("AGNES_API_KEY not found. Add it to the active Hermes profile .env")


def file_to_data_uri(path):
    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"image file not found: {p}")
    mime, _ = mimetypes.guess_type(str(p))
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def call_api(prompt, model, size, image_inputs=None, output_format="url", timeout=180):
    payload = {"model": model, "prompt": prompt, "size": size}

    if image_inputs:
        payload["extra_body"] = {
            "image": image_inputs,
            "response_format": output_format,
        }
    elif output_format == "b64_json":
        payload["return_base64"] = True
    else:
        payload["extra_body"] = {"response_format": "url"}

    headers = {
        "Authorization": f"Bearer {get_api_key()}",
        "Content-Type": "application/json",
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(ENDPOINT, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"API error {e.code}: {body[:200]}")


def _https_url(url: str) -> str:
    if not isinstance(url, str) or not url.startswith("https://"):
        raise RuntimeError("image URL must be https")
    return url


def save_result(result, outdir):
    if "data" not in result or not result["data"]:
        raise RuntimeError(f"No image data in response: {json.dumps(result)[:200]}")

    item = result["data"][0]
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    fpath = out / f"agnes_{int(time.time())}.png"

    if item.get("url"):
        with urllib.request.urlopen(_https_url(item["url"]), timeout=120) as resp:
            fpath.write_bytes(resp.read())
        return str(fpath)

    if item.get("b64_json"):
        fpath.write_bytes(base64.b64decode(item["b64_json"]))
        return str(fpath)

    raise RuntimeError(f"No url or b64_json in response: {json.dumps(result)[:200]}")


def main():
    parser = argparse.ArgumentParser(description="Agnes AI free image generation")
    parser.add_argument("prompt", help="Text prompt for image generation or editing")
    parser.add_argument("--image", nargs="*", default=[], help="Input public HTTPS image URL(s) or Data URI(s) for img2img")
    parser.add_argument("--image-file", nargs="*", default=[], help="Local image file(s); converted to Data URI for img2img")
    parser.add_argument("--size", default=DEFAULT_SIZE, help=f"Output size (default: {DEFAULT_SIZE})")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Model name (default: {DEFAULT_MODEL})")
    parser.add_argument("--outdir", default=DEFAULT_OUTDIR, help=f"Output directory (default: {DEFAULT_OUTDIR})")
    parser.add_argument("--format", choices=["url", "b64_json"], default="url", help="API response format")
    args = parser.parse_args()

    image_inputs = []
    for u in args.image or []:
        if u.startswith("data:image/"):
            image_inputs.append(u)
        else:
            image_inputs.append(_https_url(u))
    image_inputs.extend(file_to_data_uri(p) for p in (args.image_file or []))

    print(f"Generating via Agnes: {args.prompt[:90]}...")
    result = call_api(args.prompt, args.model, args.size, image_inputs=image_inputs or None, output_format=args.format)
    fpath = save_result(result, args.outdir)
    print(fpath)


if __name__ == "__main__":
    main()
