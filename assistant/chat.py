from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda

from assistant.agent import get_agent
from assistant.usercontext import UserContext


async def _send_message_impl(inputs: dict):
    user_ctx = UserContext(user_id=str(inputs["user_id"]))
    config_thread: RunnableConfig = {
        "configurable": {"thread_id": f"{inputs['conversation_id']}"}
    }
    return await get_agent().ainvoke(
        {"messages": [HumanMessage(content=inputs["message"])]},
        config=config_thread,
        context=user_ctx,
    )


_retryable_send = RunnableLambda(_send_message_impl).with_retry(
    stop_after_attempt=3,
    wait_exponential_jitter=True,
)


async def send_message(user_id: int, conversation_id: int, message: str):
    return await _retryable_send.ainvoke(
        {
            "user_id": user_id,
            "conversation_id": conversation_id,
            "message": message,
        }
    )
