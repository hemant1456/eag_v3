import hashlib
import json
from pathlib import Path
from schemas import MemoryItem
import uuid
from datetime import datetime
from schemas import MemoryItem, ToolCall


def _load():
    memory_path = Path("./state/memory.json")
    if memory_path.exists():
        with open(str(memory_path)) as f:
            return [MemoryItem.model_validate(item) for item in json.load(f)]
    else:
        return []

def _save(items):
    memory_path = Path("./state/memory.json")
    with open(str(memory_path),'w') as f:
        f.write(json.dumps([item.model_dump(mode='json') for item in items]))

def read(query:str,history:list[dict]) ->list[MemoryItem]:
    keywords = set(word.lower() for word in query.split(" "))
    items = _load()
    to_return = [item for item in items if set(item.keywords) & keywords]
    return to_return

def record_outcome(tool_call: ToolCall, result_text: str, artifiact_id: str|None,run_id: str, goal_id: str)->None:
    mem_items = _load()
    new_item = MemoryItem(
        id = uuid.uuid4().hex[:8],
        kind= "tool_outcome",
        keywords=tool_call.name.split('_')+[str(v) for v in tool_call.arguments.values()],
        descriptor=f"{tool_call.name} was called with {tool_call.arguments}",
        value={"tool":tool_call.name,"arguments":tool_call.arguments,"result":result_text},
        run_id = run_id,
        goal_id = goal_id,
        artifact_id=artifiact_id,
        created_at= datetime.now(),
        source="tool_call"
    )
    mem_items.append(new_item)
    _save(mem_items)

