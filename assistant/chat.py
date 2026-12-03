from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from assistant.agent import get_agent
from assistant.usercontext import UserContext


async def send_message(user_id: int, conversation_id: int, message: str):
    user_ctx = UserContext(user_id=str(user_id))
    config_thread: RunnableConfig = {
        "configurable": {"thread_id": f"{conversation_id}"}
    }
    return await get_agent().ainvoke(
        {"messages": [HumanMessage(content=message)]},
        config=config_thread,
        context=user_ctx,
    )
