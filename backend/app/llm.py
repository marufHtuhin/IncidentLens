"""LLM access via OpenRouter (optional) with a graceful offline fallback.

If OPENROUTER_API_KEY is set, the agent asks the model to polish the RCA
summary and recommendation text. If it is unset (or the call fails), the
agent falls back to a deterministic template/keyword mode — the full
investigation still works, because hypothesis generation and validation
are rule-based over the timeline and retrieved runbooks (see analysis.py).

The model is NEVER the sole decider: hypotheses, confidence and citations
come from the deterministic engine in both modes.
"""

import httpx

from . import config


class LLMClient:
    def __init__(self):
        self.api_key = config.OPENROUTER_API_KEY
        self.model = config.OPENROUTER_MODEL
        self.mode = "openrouter" if self.api_key else "template"

    def polish(self, prompt: str, system: str = "") -> str | None:
        """Ask the model for a short polished paragraph. None on any failure."""
        if not self.api_key:
            return None
        try:
            # trust_env=False: ignore proxy env vars (see checker.py).
            with httpx.Client(timeout=30.0, trust_env=False) as client:
                resp = client.post(
                    config.OPENROUTER_URL,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": system or "You are a senior SRE."},
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.2,
                        "max_tokens": 400,
                    },
                )
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            return None


def template_summary(root_cause: str, top_hypothesis: dict, service: str) -> str:
    """Deterministic RCA summary used when no LLM is available."""
    return (
        f"Root cause for {service}: {top_hypothesis['title']}. "
        f"{top_hypothesis['explanation']} "
        f"Confidence {top_hypothesis['confidence']:.0%} based on "
        f"{len(top_hypothesis['evidence'])} supporting evidence items."
    )
