"""Live signing of streamed text (e.g. LLM tokens). Needs TALKSIGN_API_KEY (calls are billed)."""

import asyncio

from talksign import AsyncTalksign


async def main() -> None:
    async with AsyncTalksign() as client:
        await client.models.warmup()
        stream = client.echo.stream(avatar="arthur", language="asl")

        async def agent_tokens() -> None:
            for token in "Hi there! I can help you book a table. What time works for you?".split(" "):
                stream.push_text(token + " ")
                await asyncio.sleep(0.05)
            await stream.aclose()

        task = asyncio.create_task(agent_tokens())
        async for event in stream:
            if event.type == "sentence":
                print("signing:", event.text, event.glosses)
            elif event.type == "clip":
                print("   clip:", event.clip["gloss"])
            elif event.type == "error":
                print("  error:", event.error)
            elif event.type == "idle":
                print("   idle")
        await task


asyncio.run(main())
