from __future__ import annotations

import sys
from pathlib import Path

from .config import Config, load_config
from .core.frontmatter import read_frontmatter
from .core.model_resolver import lookup_lmstudio_model, normalize_model_name
from .llm.lm_studio import model_loaded, stream_completion
from .agentic.loop import chat_completion_with_tools
from .agentic.registry import ProviderRegistry
from .providers import PROVIDER_REGISTRY


def _make_provider(role_or_name: str, cfg: Config):
    """Resolve role or direct provider name → instance, or (None, error_str) on failure."""
    name = cfg.provider_roles.get(role_or_name, role_or_name)
    cls = PROVIDER_REGISTRY.get(name)
    if cls is None:
        return None, f"Unknown provider '{name}' (from '{role_or_name}') — register it in providers/__init__.py"
    return cls.from_config(cfg.provider_settings.get(name, {})), None


class _Abort(Exception):
    """Stop the run with this exit code, after the message has been printed."""

    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


def _fail(message: str, code: int = 2) -> "_Abort":
    print(f"[skill_router] {message}", file=sys.stderr)
    return _Abort(code)


def _parse_args(argv: list[str]) -> tuple[str, str]:
    if len(argv) < 2:
        print("Usage: skill_router <skill_path> [--args <extra>]", file=sys.stderr)
        raise _Abort(2)
    extra_args = ""
    if "--args" in argv:
        extra_args = " ".join(argv[argv.index("--args") + 1:]).strip()
    return argv[1], extra_args


def _with_context(body: str, context: str, cfg: Config) -> str:
    """Prepend the context provider's output to the skill body."""
    provider, err = _make_provider(context, cfg)
    if err:
        raise _fail(err)
    if not all(hasattr(provider, m) for m in ("fetch_context", "format_context")):
        raise _fail(
            f"Provider '{provider.group_name}' (from context '{context}') "
            "does not supply context — run this skill inside Claude Code"
        )
    err = provider.validate()
    if err:
        raise _fail(err)
    try:
        return f"{provider.format_context(provider.fetch_context())}\n\n{body}"
    except Exception as e:
        raise _fail(f"Failed to fetch context: {e}", 1)


def _tool_providers(tool_groups: list[str], cfg: Config) -> list:
    providers = []
    for group in tool_groups:
        provider, err = _make_provider(group, cfg)
        if err:
            print(f"[skill_router] {err} — skipping", file=sys.stderr)
            continue
        err = provider.validate()
        if err:
            raise _fail(err)
        providers.append(provider)
    return providers


def _run(argv: list[str]) -> int:
    skill_path, extra_args = _parse_args(argv)
    if not Path(skill_path).exists():
        raise _fail(f"Skill file not found: {skill_path}")

    effort, reasoning, needs_session_tools, context, tool_groups, max_turns, body = read_frontmatter(skill_path)
    if not effort or not reasoning:
        raise _fail(f"Could not parse frontmatter in {skill_path}")
    if needs_session_tools:
        raise _fail(
            f"{skill_path} requires session tools (MCP/Bash/Edit) — "
            "must run inside Claude Code, not via LM Studio"
        )

    cfg = load_config()
    if context:
        body = _with_context(body, context, cfg)
    providers = _tool_providers(tool_groups, cfg)

    model_name = lookup_lmstudio_model(effort, reasoning, cfg.model_tiers_path)
    if not model_name:
        raise _fail(f"No lm-studio mapping for {effort}+{reasoning}")
    if not model_loaded(model_name):
        raise _fail(f"LM Studio unavailable or model not loaded: {model_name}", 1)

    api_model_name = normalize_model_name(model_name)
    prompt = f"{body}\n\n---\n\n{extra_args}" if extra_args else body
    if providers:
        success = chat_completion_with_tools(api_model_name, prompt, ProviderRegistry(providers), max_turns=max_turns)
    else:
        success = stream_completion(api_model_name, prompt)
    return 0 if success else 1


def run(argv: list[str]) -> int:
    try:
        return _run(argv)
    except _Abort as stop:
        return stop.code
