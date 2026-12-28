"""Choose the language model from one setting, such as "ollama:gemma3:4b"."""

import re
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

# No automatic retries: one question means at most one model call.
SETTINGS: dict[str, dict[str, Any]] = {
    # Without num_ctx Ollama cuts long prompts. Thinking would only add time here.
    "ollama": {"num_ctx": 8192, "temperature": 0, "reasoning": False, "num_predict": 500},
    # The limit includes thinking, which this model does by default.
    "anthropic": {"max_tokens": 2000, "output_config": {"effort": "low"}, "max_retries": 0},
    "google_genai": {"max_output_tokens": 2000, "max_retries": 0},
}


def make_model(name: str) -> BaseChatModel:
    if name == "fake":
        return FakeModel()
    model: BaseChatModel = init_chat_model(name, **SETTINGS.get(name.split(":")[0], {}))
    return model


class FakeModel(BaseChatModel):
    """For tests and the pipeline: answers from the first store record in the prompt."""

    @property
    def _llm_type(self) -> str:
        return "fake"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        record = re.search(r"^\[(\d+)\] (.+?); tel\. (.+?);", messages[0].text, re.MULTILINE)
        if record:
            text = f"{record[2]}, tel. {record[3]}\nPRODEJNY: {record[1]}"
        else:
            text = "PRODEJNY: žádná"
        return ChatResult(generations=[ChatGeneration(message=AIMessage(text))])
