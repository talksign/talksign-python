"""Records 6 seconds of EchoFrameSource output to out.mp4. Needs talksign[video] and TALKSIGN_API_KEY."""

import asyncio

import av

from talksign import AsyncTalksign
from talksign.video import EchoFrameSource


async def main() -> None:
    async with AsyncTalksign() as client:
        source = EchoFrameSource.from_client(client, avatar="arthur", width=640, height=360, fps=30)
        source.push_text("Welcome to Talksign. Nice to meet you.")
        with av.open("out.mp4", "w") as out:
            stream = out.add_stream("libx264", rate=30)
            stream.width, stream.height, stream.pix_fmt = 640, 360, "yuv420p"
            n = 0
            async for frame in source:
                for packet in stream.encode(av.VideoFrame.from_ndarray(frame, format="rgb24")):
                    out.mux(packet)
                n += 1
                if n >= 180:
                    break
            for packet in stream.encode():
                out.mux(packet)
        await source.aclose()


asyncio.run(main())
