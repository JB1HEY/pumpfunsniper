import asyncio
import json
from datetime import datetime

import websockets

from config import WSS_URL, PUMP_PROGRAM, KNOWN_KEYS


async def stream_tokens(on_new_token):
    """
    Stream new pump.fun token creates via WebSocket.
    Calls on_new_token(token_dict) for each new token detected.

    token_dict keys: mint, creator, sig, ts
    """
    sub = json.dumps({
        "jsonrpc": "2.0", "id": 1,
        "method": "logsSubscribe",
        "params": [
            {"mentions": [str(PUMP_PROGRAM)]},
            {"commitment": "confirmed"}
        ]
    })

    while True:
        try:
            async with websockets.connect(
                WSS_URL, ping_interval=20, ping_timeout=30
            ) as ws:
                await ws.send(sub)
                print(f"  \033[92mConnected to WebSocket. Streaming...\033[0m\n")

                async for raw in ws:
                    data = json.loads(raw)
                    if "params" not in data:
                        continue

                    value = data["params"]["result"].get("value", {})
                    logs = value.get("logs", [])

                    # only care about Create instructions
                    if not any("Instruction: Create" in l for l in logs):
                        continue

                    sig = value.get("signature", "")

                    # extract account keys
                    keys = []
                    tx_data = value.get("transaction", {})
                    if isinstance(tx_data, dict):
                        msg = tx_data.get("transaction", {}).get("message", {})
                        keys = msg.get("accountKeys", [])

                    # filter known programs to isolate mint + creator
                    unknown = [k for k in keys if k not in KNOWN_KEYS]
                    mint_addr = unknown[0] if len(unknown) > 0 else None
                    creator_addr = unknown[1] if len(unknown) > 1 else None

                    if not mint_addr:
                        continue

                    token = {
                        "mint": mint_addr,
                        "creator": creator_addr or mint_addr,
                        "sig": sig,
                        "ts": datetime.now().strftime("%H:%M:%S"),
                    }

                    await on_new_token(token)

        except Exception as e:
            print(f"  \033[91mWS error: {e}. Reconnecting in 3s...\033[0m")
            await asyncio.sleep(3)
