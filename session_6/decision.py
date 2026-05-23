from llm_gatewayV3.client import LLM
import json
from schemas import DecisionOutput, Goal, MemoryItem, ToolCall
llm= LLM()


def next_step(goal:Goal,hits, attached, history, mcp_tools) -> DecisionOutput:
    prompt = f'''You are a decision maker agent. Return ONLY a JSON object with EXACTLY these two keys and no others:
        {{"answer": <string or null>, "tool_call": <object or null>}}

        Exactly one of "answer" and "tool_call" must be non-null; the other must be null.
        - To answer directly: {{"answer": "<text>", "tool_call": null}}
        - To call a tool:    {{"answer": null, "tool_call": {{"name": "<tool>", "arguments": {{...}}}}}}

        Do NOT include any other top-level keys (no "type", no "schema", no wrapping).
        Do NOT wrap the object in markdown fences.

        Rules:
        1. Never return both answer and tool_call, and never return neither.
        2. Never pass a string starting with "art:" as a tool argument.
        3. If a goal requires extraction or synthesis, answer must be at least 3 sentences.

        Goal: {goal.text}
        memory_hits: {"\n".join([h.descriptor for h in hits])}
        History: {json.dumps(history[-5:],indent=2)}
        Attached_artifacts: {"\n".join([f"{art_id}: {data[:500].decode(errors='replace')}" for art_id,data in attached]) or "none"}
        Available tools: {json.dumps(mcp_tools,indent=2)}
        '''
    auto_route = 'decision'
    response = llm.chat(prompt=prompt,auto_route=auto_route, response_format={"type":'json_object'})["text"]
    output = DecisionOutput.model_validate_json(response)
    return output
