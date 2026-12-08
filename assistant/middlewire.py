import json
from collections.abc import Awaitable, Callable
from typing import Any
from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import (
    AnyMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    trim_messages,
)
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.runtime import Runtime
from assistant.config import get_llm
from assistant.state import RentalPropertyState
from assistant.store_tools import describe_preferences, load_preferences
from assistant.system_promt import BASE_SYSTEM_PROMPT
from assistant.usercontext import UserContext

SUMMARY_HEADER = "\n\n### Earlier Conversation Summary\n"

CONTEXT_FULL_MARKER = (
    "\n\n### Context Marker: CONTEXT FULL"
    "\nThis conversation has outgrown the context window: everything older than the "
    "latest turn exists only in the summary above. Earlier messages are no longer "
    "available verbatim, so tell the user the context is full and suggest starting "
    "a new chat if they need those details."
)

TOOL_CALL_CORRECTION = (
    "The tool call you just made was rejected before it ran, so the tool never "
    "executed:\n{detail}\n\n"
    "Call the same tool again with arguments that satisfy its schema (respect the "
    "documented minimums, maximums and lengths). Do not repeat the rejected "
    "values; if you do not know a valid value, ask the user for it instead."
)


class SummarizeAndTrimMiddleware(AgentMiddleware[RentalPropertyState, UserContext]):
    state_schema = RentalPropertyState

    def __init__(self, max_tokens: int = 1000):
        super().__init__()
        self.max_tokens = max_tokens

    async def abefore_agent(
        self, state: RentalPropertyState, runtime: Runtime[UserContext]
    ) -> dict[str, Any] | None:
        messages: list[AnyMessage] = state.get("messages", [])
        summary: str = state.get("conversation_summary", "")
        context_full: bool = bool(state.get("context_full", False))

        saved_preferences: dict[str, Any] = {}
        if runtime.store and runtime.context:
            saved_preferences = await load_preferences(
                runtime.store, runtime.context.user_id
            )

        trimmed_messages = trim_messages(
            messages=messages,
            max_tokens=self.max_tokens,
            token_counter="approximate",
            strategy="last",
            start_on="human",
            include_system=False,
            allow_partial=False,
        )

        kept_ids = {m.id for m in trimmed_messages}
        removed_messages = [
            m for m in messages
            if not isinstance(m, SystemMessage) and m.id not in kept_ids
        ]

        if removed_messages:
            serialized_removed = [
                {"role": m.type, "content": m.content} for m in removed_messages
            ]
            new_summary_response = await get_llm().ainvoke(
                f"""You are a summary assistant for rental property AI.
                Summarize the messages in a conversation following the AI's system prompt and messages.
                Return only the new summary that will replace the previous summary.
                Keep it under 200 tokens.
                You dont need to store relult of previous search.You just need to keep what the user wants based one these data:

                previous_summary: {summary or "No previous summary exists"}
                messages: {json.dumps(serialized_removed)}
                """
            )
            print("-" * 50)
            print(
                f"Summarized the conversation:\n"
                f"Previous summary: {summary}\n"
                f"New Summary: {new_summary_response.content}\n"
            )
            print("-" * 50)
            summary = str(new_summary_response.content).strip()

        # A single surviving turn means the window can no longer keep history;
        # flag the thread so the model and later turns know it is full.
        if len(trimmed_messages) == 1 and summary:
            context_full = True

        system_content = BASE_SYSTEM_PROMPT
        if saved_preferences:
            system_content += (
                "\n\nUser's saved search preferences: "
                f"{describe_preferences(saved_preferences)}. "
                "Use these as defaults unless the user states otherwise."
            )
        if summary:
            system_content += f"{SUMMARY_HEADER}{summary}"
        if context_full:
            system_content += CONTEXT_FULL_MARKER

        updated_system_message = SystemMessage(content=system_content)

        return {
            "messages": [
                RemoveMessage(id=REMOVE_ALL_MESSAGES),
                updated_system_message,
                *trimmed_messages,
            ],
            "conversation_summary": summary,
            "context_full": context_full,
        }


class ToolCallValidationMiddleware(AgentMiddleware[RentalPropertyState, UserContext]):
    """Feed provider-side tool-argument rejections back to the model.

    Some OpenAI-compatible providers validate tool arguments against the JSON
    schema before returning the call. A bad argument then fails the whole model
    request, so the tool never runs, no error `ToolMessage` is produced, and the
    exception reaches the API as a 500. Retry the model once with the provider's
    complaint so it can correct its own arguments.
    """

    async def awrap_model_call(
        self,
        request: ModelRequest[UserContext],
        handler: Callable[[ModelRequest[UserContext]], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        try:
            return await handler(request)
        except Exception as error:
            detail = _tool_call_rejection(error)
            if detail is None:
                raise
            correction = HumanMessage(
                content=TOOL_CALL_CORRECTION.format(detail=detail)
            )
            return await handler(
                request.override(messages=[*request.messages, correction])
            )


def _tool_call_rejection(error: Exception) -> str | None:
    """Return the provider's message when it rejected the tool call arguments."""
    detail = str(getattr(error, "message", "") or error).strip()
    if "tool call validation" not in detail.lower():
        return None
    return detail
