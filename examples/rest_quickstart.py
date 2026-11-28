"""REST quickstart: realtime clips, gloss, studio video and balance. Needs TALKSIGN_API_KEY (calls are billed)."""

from talksign import Talksign

client = Talksign()

res = client.speech_to_sign.realtime("Hello, how are you?", avatar="arthur", language="asl")
for clip in res["data"]["playlist"]:
    print(clip["gloss"], clip["url"])
print("cost:", res["usage"]["costUsd"], "USD")

print(client.speech_to_sign.gloss("Nice to meet you")["data"]["glosses"])
print(client.balance.retrieve()["available_usd"], "USD left")
