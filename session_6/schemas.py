from datetime import datetime
from pydantic import BaseModel, Field

from typing import Literal

class MemoryItem(BaseModel):
    id: str = Field(description="a unique id string for this memory item")
    kind: Literal["fact","preference","tool_outcome","scratchpad"]
    keywords: list[str] = Field(description="A list of keyword which can be used for cheap search later on")
    descriptor: str = Field(description="human readable one line that describes the item")
    value: dict = Field(description="it stores the payload in structured dict way")
    artifact_id: str | None = Field(None,description="if file is large, the id to access it")
    source: str = Field(description="from where did we get this information for example from tool_call or user_query")
    run_id: str = Field(description="which run created this item")
    goal_id: str | None = Field(None,description="is this related to a particular goal")
    confidence: float = Field(1.0,description="how confidenct of this between 0 and 1")
    created_at: datetime = Field(description="when was this item last updated/created")


class Artifact(BaseModel):
    id: str = Field(description="looks like art:<some-hash>")
    content_type:str = Field(description="type of content for exmaple application/json or text/html")
    size_bytes :int = Field(description="size of artifact")
    source : str = Field(description="where it came from url or file path")
    descriptor: str = Field(description="one line description of the item")


class Goal(BaseModel):
    text: str = Field(description="what we want to achieve")
    done: bool = Field(False,description="whether the goal is completed or not")
    attach_artifact_id: str | None = Field(None,description="attach the artifact id which will be used to load context needed to solve the problem")

class Observation(BaseModel):
    goals: list[Goal]

class ToolCall(BaseModel):
    name: str = Field(description="name of the tool")
    arguments: dict = Field(description="arguments that will go into the tool call")
 

class DecisionOutput(BaseModel):
    answer: str| None = Field(None, description="final answer")
    tool_call : ToolCall | None = Field(None,description="any tool call required to get answer")

    def model_post_init(self,__context):
        both= self.answer is not None  and self.tool_call is not None
        neither= self.answer  is None and self.tool_call is None
        if both or neither:
            raise ValueError("exactly one of answer and tool_call must be set")
    
    @property
    def is_answer(self) ->bool:
        return self.answer is not None
