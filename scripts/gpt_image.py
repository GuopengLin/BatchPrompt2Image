#!/usr/bin/env python3
"""Generate PPT page images via Azure OpenAI or the OpenAI API.

Config:
  cp config/gpt-image.config.example.json config/gpt-image.config.json
  # Fill provider/api_key and, for Azure, endpoint in config/gpt-image.config.json

Two modes:

  single  python3 -m scripts.gpt_image --prompt-file input/foo.txt --output output/out.png
          python3 -m scripts.gpt_image --prompt "..." --output output/out.png

  batch   python3 -m scripts.gpt_image --manifest output/manifest.json

Batch manifest schema:
  {
    "output_dir": "output/foo_20260509_143022",
    "pages": [
      {"prompt": "...", "filename": "page_01.png"},
      {"prompt": "...", "filename": "page_02.png"}
    ]
  }

Rate limit: the upstream API may enforce per-minute limits. This script caps starts at
MAX_REQ_PER_MIN (default 5) and in-flight requests at MAX_CONCURRENCY
(default 3) so a single batch run stays within budget.
"""
import argparse
import base64
import json
import os
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from openai import OpenAI

CONFIG_ENV = "GPT_IMAGE_CONFIG"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "gpt-image.config.json"
AZURE_DEFAULT_MODEL = "gpt-image-2-1"
OPENAI_DEFAULT_MODEL = "gpt-image-2"

CONFIG_DEFAULTS = {
    "provider": "azure",
    "endpoint": "",
    "base_url": "",
    "deployment": "",
    "model": "",
    "api_key": "",
    "organization": "",
    "project": "",
    "size": "2048x1152",
    "quality": "",
    "request_timeout": 900,
    "max_req_per_min": 5,
    "max_concurrency": 3,
    "max_retries": 3,
}

COMMON_ENV_OVERRIDES = {
    "provider": "GPT_IMAGE_PROVIDER",
    "model": "GPT_IMAGE_MODEL",
    "size": "IMAGE_SIZE",
    "quality": "IMAGE_QUALITY",
    "request_timeout": "IMAGE_TIMEOUT",
    "max_req_per_min": "MAX_REQ_PER_MIN",
    "max_concurrency": "MAX_CONCURRENCY",
    "max_retries": "MAX_RETRIES",
}

PROVIDER_ENV_OVERRIDES = {
    "azure": {
        "endpoint": "AZURE_OPENAI_ENDPOINT",
        "deployment": "AZURE_OPENAI_DEPLOYMENT",
        "api_key": "AZURE_OPENAI_API_KEY",
    },
    "openai": {
        "api_key": "OPENAI_API_KEY",
        "base_url": "OPENAI_BASE_URL",
        "organization": "OPENAI_ORG_ID",
        "project": "OPENAI_PROJECT_ID",
    },
}


@dataclass(frozen=True)
class Settings:
    config_path: Path
    provider: str
    endpoint: str
    model: str
    api_key: str
    organization: str
    project: str
    size: str
    quality: str
    request_timeout: float
    max_req_per_min: int
    max_concurrency: int
    max_retries: int


def _read_config(config_path: Path) -> dict:
    if not config_path.exists():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid JSON config {config_path}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"config must be a JSON object: {config_path}")
    return data


def _as_int(config: dict, key: str) -> int:
    try:
        return int(config[key])
    except (TypeError, ValueError) as e:
        raise ValueError(f"config value {key!r} must be an integer") from e


def _as_float(config: dict, key: str) -> float:
    try:
        return float(config[key])
    except (TypeError, ValueError) as e:
        raise ValueError(f"config value {key!r} must be a number") from e


def _as_str(config: dict, key: str) -> str:
    value = config[key]
    if value is None:
        return ""
    return str(value).strip()


def project_path(path: str | Path) -> Path:
    path = Path(path).expanduser()
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def load_settings(config_path: str | None = None) -> Settings:
    path_value = config_path or os.environ.get(CONFIG_ENV)
    path = project_path(path_value) if path_value else DEFAULT_CONFIG_PATH
    config = {**CONFIG_DEFAULTS, **_read_config(path)}

    for key, env_name in COMMON_ENV_OVERRIDES.items():
        if env_name in os.environ:
            config[key] = os.environ[env_name]

    provider = _as_str(config, "provider").lower() or "azure"
    if provider not in PROVIDER_ENV_OVERRIDES:
        raise ValueError("config value 'provider' must be either 'azure' or 'openai'")

    for key, env_name in PROVIDER_ENV_OVERRIDES[provider].items():
        if env_name in os.environ:
            config[key] = os.environ[env_name]

    endpoint = _as_str(config, "base_url") or _as_str(config, "endpoint")
    model = _as_str(config, "model")
    if not model and provider == "azure":
        model = _as_str(config, "deployment") or AZURE_DEFAULT_MODEL
    elif not model:
        model = OPENAI_DEFAULT_MODEL

    return Settings(
        config_path=path,
        provider=provider,
        endpoint=endpoint,
        model=model,
        api_key=_as_str(config, "api_key"),
        organization=_as_str(config, "organization"),
        project=_as_str(config, "project"),
        size=_as_str(config, "size"),
        quality=_as_str(config, "quality"),
        request_timeout=_as_float(config, "request_timeout"),
        max_req_per_min=_as_int(config, "max_req_per_min"),
        max_concurrency=_as_int(config, "max_concurrency"),
        max_retries=_as_int(config, "max_retries"),
    )


def validate_settings(settings: Settings) -> None:
    missing = []
    if settings.provider == "azure" and not settings.endpoint:
        missing.append("endpoint / AZURE_OPENAI_ENDPOINT")
    if not settings.api_key:
        env_name = "AZURE_OPENAI_API_KEY" if settings.provider == "azure" else "OPENAI_API_KEY"
        missing.append(f"api_key / {env_name}")
    if missing:
        raise ValueError(
            "missing required config: "
            + ", ".join(missing)
            + f". Fill {settings.config_path} or set the matching environment variables."
        )


class RateLimiter:
    """Sliding-window limiter: at most `max_per_minute` acquire() calls per 60s."""

    def __init__(self, max_per_minute: int):
        self.max = max_per_minute
        self.times: deque = deque()
        self.lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self.lock:
                now = time.time()
                while self.times and now - self.times[0] >= 60:
                    self.times.popleft()
                if len(self.times) < self.max:
                    self.times.append(now)
                    return
                wait = 60 - (now - self.times[0]) + 0.2
            time.sleep(wait)


def make_client(settings: Settings) -> OpenAI:
    validate_settings(settings)
    kwargs = {
        "api_key": settings.api_key,
        "timeout": settings.request_timeout,
    }
    if settings.endpoint:
        kwargs["base_url"] = settings.endpoint
    if settings.organization:
        kwargs["organization"] = settings.organization
    if settings.project:
        kwargs["project"] = settings.project
    return OpenAI(
        **kwargs,
    )


def generate_one(client: OpenAI, prompt: str, output_path: Path,
                 settings: Settings, limiter: RateLimiter | None = None,
                 label: str = "") -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    for attempt in range(1, settings.max_retries + 1):
        if limiter:
            limiter.acquire()
        try:
            kwargs = {
                "model": settings.model,
                "prompt": prompt,
                "n": 1,
                "size": settings.size,
            }
            if settings.quality:
                kwargs["quality"] = settings.quality
            resp = client.images.generate(**kwargs)
            data = base64.b64decode(resp.data[0].b64_json)
            output_path.write_bytes(data)
            print(f"[ok] {label or output_path.name} -> {output_path}", flush=True)
            return output_path
        except Exception as e:
            last_err = e
            print(
                f"[retry {attempt}/{settings.max_retries}] "
                f"{label or output_path.name}: {e}",
                flush=True,
            )
            if attempt < settings.max_retries:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"failed after {settings.max_retries} attempts: {last_err}")


def run_single(prompt: str, output: str, settings: Settings) -> Path:
    client = make_client(settings)
    return generate_one(client, prompt, project_path(output), settings)


def manifest_output_dir(manifest_path: str | Path) -> Path:
    manifest = json.loads(project_path(manifest_path).read_text(encoding="utf-8"))
    output_dir = project_path(manifest["output_dir"])
    return output_dir


def run_batch(manifest_path: str | Path, settings: Settings) -> Path:
    manifest = json.loads(project_path(manifest_path).read_text(encoding="utf-8"))
    output_dir = project_path(manifest["output_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)
    pages = manifest["pages"]
    print(f"[batch] {len(pages)} pages -> {output_dir} "
          f"(concurrency={settings.max_concurrency}, "
          f"rate={settings.max_req_per_min}/min)", flush=True)

    client = make_client(settings)
    limiter = RateLimiter(settings.max_req_per_min)

    failures: list[tuple[str, str]] = []
    with ThreadPoolExecutor(max_workers=settings.max_concurrency) as pool:
        futures = {}
        for i, page in enumerate(pages, 1):
            filename = page.get("filename") or f"page_{i:02d}.png"
            out = output_dir / filename
            label = f"{i}/{len(pages)} {filename}"
            futures[
                pool.submit(generate_one, client, page["prompt"], out, settings, limiter, label)
            ] = label
        for fut in as_completed(futures):
            label = futures[fut]
            try:
                fut.result()
            except Exception as e:
                failures.append((label, str(e)))
                print(f"[fail] {label}: {e}", flush=True)

    ok = len(pages) - len(failures)
    print(f"\n[done] {ok}/{len(pages)} succeeded -> {output_dir}", flush=True)
    if failures:
        for label, err in failures:
            print(f"  - {label}: {err}", flush=True)
        sys.exit(1)
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate PPT page images via GPT Image")
    parser.add_argument(
        "--config",
        help="JSON config file path (default: config/gpt-image.config.json or GPT_IMAGE_CONFIG)",
    )
    parser.add_argument("--prompt", help="single prompt text (small prompts only; prefer --prompt-file)")
    parser.add_argument("--prompt-file", help="file containing single prompt text")
    parser.add_argument("--output", help="output path for single mode")
    parser.add_argument("--manifest", help="batch manifest JSON file")
    args = parser.parse_args()

    if args.manifest:
        try:
            settings = load_settings(args.config)
            validate_settings(settings)
        except ValueError as e:
            parser.error(str(e))
        run_batch(args.manifest, settings)
        return

    if not args.output:
        parser.error("--output is required in single mode")
    if args.prompt_file:
        prompt = project_path(args.prompt_file).read_text(encoding="utf-8")
    elif args.prompt:
        prompt = args.prompt
    else:
        parser.error("provide --prompt, --prompt-file, or --manifest")
    try:
        settings = load_settings(args.config)
        validate_settings(settings)
    except ValueError as e:
        parser.error(str(e))
    run_single(prompt, args.output, settings)


if __name__ == "__main__":
    main()
