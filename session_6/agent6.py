import argparse
import asyncio
import uuid
import json
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import memory
import perception
import action
import decision
import artifacts
from schemas import Goal
import argparse

MAX_ITERATIONS = 20

async def run(query: str) -> str:
    run_id = uuid.uuid4().hex[:8]
    history = []
    prior_goals = []

    # Step 0: persist any facts in the user's query to memory
    # (this is what makes Query C work — mom's birthday survives to run 2)
    # TODO: call memory.remember() here — but we haven't built that yet
    # we'll add it after

    # set up MCP connection
    server_params = StdioServerParameters(command="uv", args=["run", "mcp_server.py"])
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_result = await session.list_tools()
            mcp_tools = [
                {"name": t.name, "description": t.description, 
                 "inputSchema": t.inputSchema}
                for t in tools_result.tools
            ]

            for it in range(1, MAX_ITERATIONS + 1):
                # Step 1: recall
                hits = memory.read(query, history)

                # Step 2: perceive
                obs = perception.observe(query, hits, history, prior_goals, run_id)
                prior_goals = obs.goals

                # Step 3: check if done
                if all(g.done for g in obs.goals):
                    break

                # Step 4: get first unfinished goal
                goal = next(g for g in obs.goals if not g.done)

                # Step 5: attach artifact if needed
                attached = []
                if goal.attach_artifact_id and artifacts.exists(goal.attach_artifact_id):
                    attached.append((
                        goal.attach_artifact_id,
                        artifacts.get_bytes(goal.attach_artifact_id)
                    ))

                # Step 6: decide
                out = decision.next_step(goal, hits, attached, history, mcp_tools)

                # Step 7: if answer, record and continue
                if out.is_answer:
                    history.append({"iter": it, "kind": "answer",
                                    "goal": goal.text, "text": out.answer})
                    continue

                # Step 8: execute tool
                descriptor, art_id = await action.execute(session, out.tool_call)

                # Step 9: record outcome
                memory.record_outcome(out.tool_call, descriptor, art_id, run_id, goal.text)

                history.append({"iter": it, "kind": "action",
                                "goal": goal.text, "tool": out.tool_call.name,
                                "arguments": out.tool_call.arguments,
                                "result": descriptor, "artifact_id": art_id})

    # return last answer from history
    answers = [h["text"] for h in history if h["kind"] == "answer"]
    return answers[-1] if answers else "No answer produced."

if __name__ == "__main__":
    import sys
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="hey how are you doing?", type=str)
    arguments = parser.parse_args()
    print(asyncio.run(run(arguments.query)))
