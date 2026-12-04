from typing import Any
from langchain.agents.middleware import AgentState  

class RentalPropertyState(AgentState, total=False):
    search_criteria: dict[str, Any]
    matched_property: list[str]
    search_complete: bool
    search_page: int
    search_pages: int
    search_total: int
    conversation_summary: str
    context_full: bool
