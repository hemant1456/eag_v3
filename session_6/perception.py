
from schemas import MemoryItem, Goal, Observation
from llm_gatewayV3.client import LLM
import json

llm = LLM()

def observe(query: str,hits: list[MemoryItem],history: list[dict],
    prior_goals: list[Goal],
    run_id: str) -> Observation:
    if prior_goals:
        goals_text= "\n".join([
            f"{'[Done]' if goal.done else '[Open]'} {goal.text} "+
            f"artifact: {goal.attach_artifact_id if goal.attach_artifact_id else ''}" for goal in prior_goals
            ])
    else:
        goals_text="none"

    prompt = f'''
    you are observation module of agent, your task is to maintain updated goal list
    Rules:
    1. if prior goals are empty, decompose query into multiple goals
    2. Mark each goal done=true ONLY when history contains a kind="answer" entry that satisfies it. A tool call alone does NOT make a goal done — the agent still needs to answer using the tool's result
    3. for the first unfinished goal: if it needs raw content from previously fetched artifact, set attach_artificat_id to artificat handle from memory handle
    4. never reorder goal, never insert in the middle, never drop a goal

    Query: {query},
    prior_goals: {goals_text},
    history: {json.dumps(history,indent=2)}
    Memory Hits: {"\n".join([
        f'{hit.descriptor} artifact_id: {hit.artifact_id}' for hit in hits
        ])}

    Return json matching this string:
    {{"goals":[{{"text":"","done":true/false,"attach_artifact_id":"art:..." or null}}]}}
    '''
    auto_route = 'perception'
    response = llm.chat(prompt=prompt,auto_route=auto_route,response_format={'type':'json_object'},provider='g',temperature=1.0)['text']
    return Observation.model_validate_json(response)

