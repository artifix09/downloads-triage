"""The cloud providers a person may choose (D75, D78). A fixed list, as data.

Each provider is pinned to one HTTPS host and its OpenAI-compatible base path.
G11 (D77) allows only the chosen provider's own host, compared whole, so this
list is also the guard's allowlist: a host that is not here can never be sent
anything, whatever the settings say. There is no custom endpoint.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    company: str
    host: str
    base_path: str

    @property
    def chat_url(self):
        return f"https://{self.host}{self.base_path}/chat/completions"

    @property
    def models_url(self):
        return f"https://{self.host}{self.base_path}/models"


_ALL = (
    Provider("gemini", "Gemini", "Google", "generativelanguage.googleapis.com", "/v1beta/openai"),
    Provider("xai", "Grok", "xAI", "api.x.ai", "/v1"),
    Provider("groq", "Groq", "Groq", "api.groq.com", "/openai/v1"),
    Provider("openrouter", "OpenRouter", "OpenRouter", "openrouter.ai", "/api/v1"),
    Provider("mistral", "Mistral", "Mistral AI", "api.mistral.ai", "/v1"),
    Provider("openai", "OpenAI", "OpenAI", "api.openai.com", "/v1"),
)

PROVIDERS = {provider.id: provider for provider in _ALL}
