import json
from typing import Any
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AnyMessage, RemoveMessage, SystemMessage, trim_messages
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.runtime import Runtime
from assistant.config import llm
from assistant.state import RentalPropertyState
from assistant.system_promt import BASE_SYSTEM_PROMPT
from assistant.usercontext import UserContext

SUMMARY_HEADER = "\n\n### Earlier Conversation Summary\n"


class SummarizeAndTrimMiddleware(AgentMiddleware[RentalPropertyState, UserContext]):
    state_schema = RentalPropertyState

    def __init__(self, max_tokens: int = 500):
        super().__init__()
        self.max_tokens = max_tokens

    async def abefore_agent(
        self, state: RentalPropertyState, runtime: Runtime[UserContext]
    ) -> dict[str, Any] | None:
        messages: list[AnyMessage] = state.get("messages", [])
        summary: str = state.get("conversation_summary", "")

        preferred_city = ""
        if runtime.store and runtime.context:
            item = await runtime.store.aget(("users", runtime.context.user_id), "preferences")
            if item and item.value.get("preferred_city"):
                preferred_city = item.value["preferred_city"]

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
            new_summary_response = await llm.ainvoke(
                f"""You are a summary assistant for rental property AI.
                Summarize the messages in a conversation following the AI's system prompt and messages.
                Return only the new summary that will replace the previous summary.

                agent_system_prompt: {BASE_SYSTEM_PROMPT}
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

        system_content = BASE_SYSTEM_PROMPT
        if preferred_city:
            system_content += f"\n\nUser's saved preferred city: {preferred_city}"
        if summary:
            system_content += f"{SUMMARY_HEADER}{summary}"

        updated_system_message = SystemMessage(content=system_content)

        return {
            "messages": [
                RemoveMessage(id=REMOVE_ALL_MESSAGES),
                updated_system_message,
                *trimmed_messages,
            ],
            "conversation_summary": summary,
        }
