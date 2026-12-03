from time import sleep
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from agent import agent
from usercontext import UserContext
import json
# Same user identity shared across completely different conversation threads
user_ctx = UserContext(user_id="user_1")

# ==============================================================================
# CONVERSATION 1 (Thread 1): Summarization + Trimming + Saving Preferred City
# ==============================================================================
config_thread_1: RunnableConfig = {"configurable": {"thread_id": "conversation_thread_1"}}

turns_thread_1 = [
    (
        "Hello! I am relocating to Dhaka next month for a new software engineering job. "
        "Please save Dhaka as my preferred city for future searches. "
        "I am looking for a comfortable rental apartment in Dhaka with at least 2 bedrooms, "
        "and my maximum monthly rent budget is 22,000 BDT. "
        "Please also note for later that I prefer quiet neighborhoods, good natural light, "
        "reliable backup power, and easy access to public transport or main roads. "
        "Can you search for matching rental properties in Dhaka right now?"
    ),
    (
        "Thanks for checking! Could you look up the full details for property ID 1 and property ID 4 "
        "so I can compare them? I want to make sure I remember their exact names, cities, bedroom counts, "
        "and monthly prices before I decide which one fits my family better."
    ),
    (
        "Between the properties we just found in Dhaka, which one has the lowest monthly rent? "
        "Also, keep in mind that I might compare this with Chattogram options later if my office allows remote work."
    ),
    (
        "Okay, let's also check Chattogram! Search for rental properties in Chattogram with at least "
        "2 bedrooms and a maximum monthly budget of 20,000 BDT, and tell me what is available."
    ),
]

print("******************** STARTING CONVERSATION 1 (thread_1) ********************")
for i, user_text in enumerate(turns_thread_1, start=1):
    print(f"\n==================== THREAD 1 - TURN {i} ====================")
    print(f"User: {user_text[:100]}...")
    sleep(2)
    response = agent.invoke(
        {"messages": [HumanMessage(content=user_text)]},
        config=config_thread_1,
        context=user_ctx,
    )

    print(f"Assistant: {response['messages'][-1].content}")
    
    print("-"*50)
    for message in response['messages']:
        print(f"type:{message.type}  Content: {message.content}")

final_state_1 = agent.get_state(config_thread_1).values
print("\n==================== THREAD 1 FINAL STATE CHECK ====================")
print("Stored conversation_summary:", final_state_1.get("conversation_summary"))
print("Active messages in state:", len(final_state_1["messages"]))
for m in final_state_1["messages"]:
    if isinstance(m, SystemMessage):
        print("\n--- Thread 1 SystemMessage ---")
        print(m.content)


# ==============================================================================
# CONVERSATION 2 (Brand New Thread 2): Cross-Thread Memory via InMemoryStore
# ==============================================================================
config_thread_2: RunnableConfig = {"configurable": {"thread_id": "conversation_thread_2"}}

print("\n\n******************** STARTING CONVERSATION 2 (thread_2) ********************")
print("Testing cross-conversation memory with a brand-new thread_id and same UserContext...\n")

response_thread_2 = agent.invoke(
    {
        "messages": [
            HumanMessage(
                content="Hi! I'm starting a fresh chat. Do you remember my preferred city, "
                "and can you search for 2-bedroom apartments there under 20,000 BDT?"
            )
        ]
    },
    config=config_thread_2,
    context=user_ctx,
)

print(f"Assistant (Thread 2): {response_thread_2['messages'][-1].content}")

final_state_2 = agent.get_state(config_thread_2).values
print("\n==================== THREAD 2 FINAL STATE CHECK ====================")
print("Thread 2 conversation_summary (should be empty):", repr(final_state_2.get("conversation_summary")))
for m in final_state_2["messages"]:
    if isinstance(m, SystemMessage):
        print("\n--- Thread 2 SystemMessage ---")
        print(m.content)


# ==============================================================================
# CONVERSATION 3 (Brand New user using thread 3): Test cross check
# ==============================================================================
user_ctx2 = UserContext(user_id="user_2")

config_thread_3: RunnableConfig = {"configurable": {"thread_id": "conversation_thread_3"}}

print("\n\n******************** STARTING CONVERSATION 3 (thread_3 using new user) ********************")
print("Testing cross-conversation memory with a brand-new user and ...\n")

response_thread_2 = agent.invoke(
    {
        "messages": [
            HumanMessage(
                content="Hi! I'm starting a fresh chat. Do you remember my preferred city, "
                "and can you search for 2-bedroom apartments there under 20,000 BDT?"
            )
        ]
    },
    config=config_thread_3,
    context=user_ctx2,
)

print(f"Assistant (Thread 2): {response_thread_2['messages'][-1].content}")

final_state_2 = agent.get_state(config_thread_3).values
print("\n==================== THREAD 3 FINAL STATE CHECK ====================")
print("Thread 3 conversation_summary (should be empty):", repr(final_state_2.get("conversation_summary")))
for m in final_state_2["messages"]:
    if isinstance(m, SystemMessage):
        print("\n--- Thread 3 SystemMessage ---")
        print(m.content)
