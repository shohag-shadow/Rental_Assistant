from typing import Any
from langchain.agents.middleware import AgentState  

class RentalPropertyState(AgentState, total=False):
    search_criteria: dict[str, Any]
    matched_property: list[int]
    search_complete: bool
    conversation_summary: str
