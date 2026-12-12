"""OpenAI-compatible local worker transport. Never expose provider error bodies."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request


class WorkerError(ValueError):
    pass


OUTPUT_LIMIT = "Completion hit the output token limit."


def truncated(attempt):
    # Includes receipts saved before finish_reason was recorded.
    transport = attempt.get("transport", {})
    return transport.get("finish_reason") == "length" or transport.get("detail") == OUTPUT_LIMIT


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def access_hint(reason):
    if not reason.startswith(("/models ", "/chat/completions ")):
        return ""
    if "HTTP 401" in reason or "HTTP 403" in reason:
        return ("Model access was denied. Check HYBRID_CODER_BASE_URL (including /v1), "
                "HYBRID_CODER_API_KEY if required, and the gateway's access rules. "
                "GITHUB_TOKEN only authenticates Git.")
    return "Check that the model server is reachable from WSL at HYBRID_CODER_BASE_URL including /v1."


def settings(continue_config=None):
    config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "hybrid-coder/settings.json"
    local = json.loads(config.read_bytes()) if config.is_file() else {}
    if not isinstance(local, dict):
        raise WorkerError("Expected a settings object in the user-local JSON file.")
    base = os.environ.get("HYBRID_CODER_BASE_URL") or local.get("HYBRID_CODER_BASE_URL")
    key = os.environ.get("HYBRID_CODER_API_KEY") or local.get("HYBRID_CODER_API_KEY")
    if not base and continue_config:
        # Import the address of the designated model from the local IDE profile.
        match = re.search(r"(?im)^ *model: *qwen4-35b-a3b *\n *apiBase: *([^\s#]+)",
                          continue_config.read_text(encoding="utf-8"))
        if match:
            base = match[1].strip("\"'")
    if not isinstance(base, str) or not base:
        raise WorkerError("Set HYBRID_CODER_BASE_URL in the environment or user-local settings.")
    try:
        url = urllib.parse.urlsplit(base)
        secure = url.scheme == "https" or (url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1"))
        if (not secure or not url.hostname or url.username or url.password or url.query or url.fragment
                or any(char.isspace() for char in base)):
            raise ValueError
        url.port
    except ValueError:
        raise WorkerError("Use an HTTPS base URL or a loopback HTTP base URL without embedded credentials.") from None
    if key is not None and (not isinstance(key, str) or any(char in key for char in "\r\n")):
        raise WorkerError("Invalid HYBRID_CODER_API_KEY setting.")
    model = os.environ.get("HYBRID_CODER_MODEL") or local.get("HYBRID_CODER_MODEL")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise WorkerError("HYBRID_CODER_MODEL must name a served model or be left empty.")
    return {"base": base.rstrip("/"), "key": key, "model": model}


def request(config, endpoint, payload, timeout):
    headers = {"Content-Type": "application/json", "User-Agent": "Hybrid-Coder/1.0"}
    if config["key"]:
        headers["Authorization"] = "Bearer " + config["key"]
    body = json.dumps(payload).encode() if payload is not None else None
    try:
        req = urllib.request.Request(config["base"] + endpoint, data=body, headers=headers)
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            return {"status": "invalid_reply", "detail": "Provider response exceeded the transport limit."}
        return {"status": "received", "body": raw.decode("utf-8", errors="replace")}
    except urllib.error.HTTPError as exc:
        return {"status": "access_error", "detail": f"{endpoint} returned HTTP {exc.code}."}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError):
            return {"status": "timeout", "detail": f"{endpoint} timed out."}
        return {"status": "access_error", "detail": f"{endpoint} failed with {type(reason).__name__}."}


def completion(receipt):
    if receipt["status"] != "received":
        return receipt, None
    try:
        body = json.loads(receipt["body"])
        choice, = body["choices"]
        finish = choice.get("finish_reason")
        text = choice["message"].get("content")
        usage = body.get("usage") or {}
        counts = {key: usage[key] for key in ("prompt_tokens", "completion_tokens") if type(usage.get(key)) is int}
        if finish == "length":
            return {"status": "invalid_reply", "finish_reason": finish, "detail": OUTPUT_LIMIT,
                    "empty_content": not (isinstance(text, str) and text.strip()), **counts}, None
        if not isinstance(text, str):
            raise ValueError
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
        return {"status": "invalid_reply", "detail": "Provider returned an invalid completion envelope."}, None
    return {"status": "received", **counts}, text.encode("utf-8", errors="replace")


class LiveWorker:
    def __init__(self, config, no_seed=False, *, max_tokens=8192):
        self.config = config
        response = request(config, "/models", None, 15)
        if response["status"] != "received":
            raise WorkerError(response["detail"])
        try:
            models = {item["id"] for item in json.loads(response["body"])["data"]}
            if not all(isinstance(item, str) and item for item in models):
                raise ValueError
            if selected := config.get("model"):
                if selected not in models:
                    raise ValueError
                model = selected
            else:
                qwen = {item for item in models if "qwen" in item.lower()}
                model, = qwen if qwen else models
        except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
            raise WorkerError("Choose a served model with HYBRID_CODER_MODEL when /models is ambiguous or the configured ID is absent.") from None
        self.identity = {"kind": "live", "model": model, "context_configured": 65536,
                         "max_tokens": max_tokens, "temperature": 0.2, "seed_sent": not no_seed,
                         "origin_digest": hashlib.sha256(config["base"].encode()).hexdigest()}

    def payload(self, prompt, seed, max_tokens, *, direct_json=False):
        payload = {"model": self.identity["model"], "messages": [{"role": "user", "content": prompt}],
                   "max_tokens": max_tokens, "temperature": self.identity["temperature"], "stream": False}
        if self.identity["seed_sent"] and seed is not None:
            payload["seed"] = seed
        if direct_json:
            payload.update(chat_template_kwargs={"enable_thinking": False}, response_format={"type": "json_object"})
        return payload

    def generate(self, prompt, seed, output, timeout, lease, max_tokens=None, *, direct_json=False):
        payload = self.payload(prompt, seed, max_tokens or self.identity["max_tokens"], direct_json=direct_json)
        dispatch = {"config": self.config, "payload": payload, "timeout": timeout}
        leases = {lease}
        if hasattr(self, "endpoint_lease"):
            leases.add(self.endpoint_lease)
        try:
            subprocess.run([sys.executable, "-I", "-B", __file__, str(output)], check=True,
                           input=json.dumps(dispatch).encode(), timeout=timeout, pass_fds=tuple(leases),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env={"PATH": os.defpath, "LC_ALL": "C.UTF-8"})
        except subprocess.TimeoutExpired:
            if not output.exists():
                save_receipt(output, {"status": "timeout", "detail": "Generation exceeded its wall time."})
        except subprocess.CalledProcessError:
            if not output.exists():
                save_receipt(output, {"status": "request_uncertain", "detail": "Transport exited without a receipt."})


def save_receipt(path, receipt):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(json.dumps(receipt).encode())
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            staged.replace(path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            staged.unlink(missing_ok=True)


if __name__ == "__main__":
    dispatch = json.load(sys.stdin)
    result = request(dispatch["config"], "/chat/completions", dispatch["payload"], dispatch["timeout"])
    save_receipt(Path(sys.argv[1]), result)
