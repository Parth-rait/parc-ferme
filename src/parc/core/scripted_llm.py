"""A toy model for tests: scripted replies in order. Track B imports it from here (D50)."""

from __future__ import annotations


class ScriptedLLMExhausted(RuntimeError):
    """More completions were asked for than replies were scripted."""


class ScriptedLLM:
    def __init__(self, replies: list[str]):
        self._replies = list(replies)
        self.prompts: list[str] = []
        self._echo = False

    @classmethod
    def echo(cls) -> ScriptedLLM:
        llm = cls([])
        llm._echo = True
        return llm

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self._echo:
            return prompt
        if len(self.prompts) > len(self._replies):
            raise ScriptedLLMExhausted(f"no scripted reply for call {len(self.prompts)}")
        return self._replies[len(self.prompts) - 1]
