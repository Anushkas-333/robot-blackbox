"""Local MQTT broker for the bench. Bind only to a trusted hotspot interface."""
import argparse,asyncio
from amqtt.broker import Broker
async def run(host,port):
    config={"listeners":{"default":{"type":"tcp","bind":f"{host}:{port}"}},
            "plugins":{"amqtt.plugins.authentication.AnonymousAuthPlugin":{"allow_anonymous":True}}}
    broker=Broker(config)
    await broker.start()
    print(f"Broker listening on {host}:{port}. Use only a trusted local network.",flush=True)
    try:await asyncio.Event().wait()
    finally:await broker.shutdown()
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--bind",default="127.0.0.1");p.add_argument("--port",type=int,default=1883);a=p.parse_args()
    try:asyncio.run(run(a.bind,a.port))
    except KeyboardInterrupt:pass
