from schemas import ToolCall
from artifacts import put
ARTIFACT_THRESHOLD= 4096

async def execute(session, tool_call: ToolCall):
    for val in tool_call.arguments.values():
        if isinstance(val,str) and val.startswith("art:"):
            return f"argument is an artifact handle, not a valid path/url",None
    result = await session.call_tool(tool_call.name,tool_call.arguments)
    text = result.content[0].text
    
    if len(text.encode())>ARTIFACT_THRESHOLD:
        artifact_id = put(text.encode(),content_type='text/plain',source=str(tool_call.arguments),descriptor=f'result of {tool_call.name}')
        return f"result of {tool_call.name} stored as artifact",artifact_id
    else:
        return text, None
    
