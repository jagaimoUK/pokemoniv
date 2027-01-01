"""Invoke actual MCP SDK stdio client; test data isolated; no production integration."""
import asyncio, json, os, sys, tempfile
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
BASE = Path(__file__).resolve().parent
fixture = Path(sys.argv[1]) if len(sys.argv)>1 else BASE/"fixture.synthetic.json"
async def main():
    with tempfile.TemporaryDirectory(prefix="tournament-mcp-") as directory:
        p = Path(directory)
        (p/".isolated-fixture").touch()
        (p/"fixture.json").write_bytes(fixture.read_bytes())
        scenario=next(iter(json.loads(fixture.read_text())["scenarios"]))
        params=StdioServerParameters(command=sys.executable,args=[str(BASE/"server.py")],env={**os.environ,"TOURNAMENT_MCP_TEST_DIR":directory})
        async def call(session, name, args={}):
            r=await session.call_tool(name,args)
            if r.isError: raise AssertionError(r.content)
            return r.structuredContent or json.loads(r.content[0].text)
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                names={t.name for t in (await session.list_tools()).tools}
                assert names=={"selection_evidence","opponent_tendency","practice_start","practice_submit","practice_history"}
                e=await call(session,"selection_evidence",{"scenario":scenario})
                assert e["new_calculation"] is False
                assert all(x["wins"]==x["outcomes"].count("W") for x in e["results"])
                t=await call(session,"opponent_tendency",{"scenario":scenario})
                assert t["future_probabilities"] is None and t["cohort"] is None
                q=await call(session,"practice_start",{"scenario":scenario,"strategy":"reverse_lure"})
                assert "key" not in q
                args={"attempt_id":q["attempt_id"],"answer":next(iter(q["options"]))}
                a=await call(session,"practice_submit",args)
                assert await call(session,"practice_submit",args)==a
                other=next(x for x in q["options"] if x!=args["answer"])
                r=await session.call_tool("practice_submit",{**args,"answer":other})
                assert r.isError
                assert len((await call(session,"practice_history"))["completed"])==1
                print(json.dumps({"tools":sorted(names),"selection":e,"tendency":t,"exercise":q,"test_attempt_saved":True,"duplicate_retry_rejected_conflict":True},ensure_ascii=False))
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                assert len((await call(session,"practice_history"))["completed"])==1
        print("PASS: MCP initialize/list/call, evidence, missing probabilities, answer retry, restart persistence (isolated SQLite)")
asyncio.run(main())
