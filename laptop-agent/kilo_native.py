"""Use the native Kilo CLI with the Kilo Gateway compatible transport for free models."""
import json
import os
import re


def native_config(model, review, env=None):
    child = dict(os.environ if env is None else env)
    # Keep user-supplied config intact and never redirect paid or third-party IDs.
    if child.get("KILO_CONFIG_CONTENT") or not re.fullmatch(
        r"kilo/[A-Za-z0-9][A-Za-z0-9._/-]*(:free|/free)", model
    ):
        return child, model
    model_id = model.removeprefix("kilo/")
    config = {"provider": {"anyhelpkilo": {
        "npm": "@ai-sdk/openai-compatible",
        "name": "Kilo Gateway",
        "options": {"baseURL": "https://api.kilo.ai/api/gateway", "apiKey": "", "timeout": 60000},
        "models": {model_id: {"name": model_id}},
    }}}
    if review:
        config["permission"] = {"*": "ask"}
    child["KILO_CONFIG_CONTENT"] = json.dumps(config)
    child["OPENCODE_DISABLE_MODELS_FETCH"] = "true"
    child["OPENCODE_DISABLE_AUTOUPDATE"] = "true"
    return child, "anyhelpkilo/" + model_id
