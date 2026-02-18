import asyncio
import sys
import json

from solana.rpc.api import Client
from solders.pubkey import Pubkey

from config import RPC_URL, USE_JITO, BUY_AMOUNT_TOKENS, SLIPPAGE_BPS, JITO_TIP_LAMPORTS
from wallet import load_wallet, load_jito_wallet, get_balance
from buy import execute_buy
from stream import stream_tokens
from bonding_curve import analyze_token, print_analysis


# -- state --
recent_tokens = {}  # mint -> creator
SHOW_CURVE_ON_STREAM = True  # show curve analysis for new tokens


async def on_new_token(token: dict, client: Client = None):
    """Callback when stream detects a new token."""
    recent_tokens[token["mint"]] = token["creator"]

    print(f"  \033[92m[{token['ts']}] NEW TOKEN\033[0m")
    print(f"    Mint:    \033[93m{token['mint']}\033[0m")
    print(f"    Creator: {token['creator']}")
    print(f"    Sig:     {token['sig'][:40]}...")
    print(f"    Solscan: https://solscan.io/tx/{token['sig']}")

    # Show quick curve analysis if enabled and client available
    if SHOW_CURVE_ON_STREAM and client:
        try:
            mint_pub = Pubkey.from_string(token["mint"])
            analysis = analyze_token(client, mint_pub, BUY_AMOUNT_TOKENS)
            if analysis and not analysis["complete"]:
                print(f"    Price:   \033[93m{analysis['price_per_million']:.6f} SOL\033[0m/1M")
                print(f"    MCap:    {analysis['market_cap_sol']:.2f} SOL")
                print(f"    Buy cost: {analysis['buy_cost_sol']:.6f} SOL ({analysis['buy_impact_percent']:.1f}% impact)")
        except Exception:
            pass  # Don't block stream on analysis errors

    print()


async def handle_input(payer, client, jito_wallet):
    """Read terminal input for buy commands."""
    loop = asyncio.get_event_loop()

    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        cmd = line.strip()

        if cmd.lower() == "q":
            print("  Exiting...")
            sys.exit(0)

        if cmd.lower() == "recent":
            items = list(recent_tokens.items())[-10:]
            print(f"\n  Last {len(items)} tokens:")
            for i, (m, c) in enumerate(items, 1):
                print(f"    {i}. \033[93m{m}\033[0m")
                print(f"       creator: {c[:30]}...")
            print()
            continue

        if cmd.lower() == "balance":
            bal = get_balance(payer.pubkey())
            print(f"  Balance: {bal:.4f} SOL\n")
            continue

        if not cmd:
            continue

        # Check for analyze command: "a <mint>"
        if cmd.lower().startswith("a "):
            addr = cmd[2:].strip()
            try:
                mint_pub = Pubkey.from_string(addr)
                print(f"  Analyzing {addr[:20]}...")
                analysis = analyze_token(client, mint_pub, BUY_AMOUNT_TOKENS)
                print_analysis(analysis, BUY_AMOUNT_TOKENS)
            except Exception as e:
                print(f"  \033[91mAnalysis failed: {e}\033[0m\n")
            continue

        # Check for buy with analysis: "buy <mint>"
        is_buy_cmd = cmd.lower().startswith("buy ")
        if is_buy_cmd:
            cmd = cmd[4:].strip()

        # parse mint address
        try:
            mint_pub = Pubkey.from_string(cmd)
        except Exception:
            print(f"  \033[91mInvalid address\033[0m\n")
            continue

        # Show analysis before buying
        print(f"  Analyzing {cmd[:20]}...")
        try:
            analysis = analyze_token(client, mint_pub, BUY_AMOUNT_TOKENS)
            if analysis:
                if analysis["complete"]:
                    print(f"  \033[93mCurve complete - token graduated to Raydium\033[0m\n")
                    continue
                print(f"    Price:      \033[93m{analysis['price_per_million']:.6f} SOL\033[0m/1M tokens")
                print(f"    Market Cap: {analysis['market_cap_sol']:.2f} SOL")
                print(f"    Buy cost:   \033[92m{analysis['buy_cost_sol']:.6f} SOL\033[0m ({analysis['buy_impact_percent']:.1f}% impact)")
                print(f"    Progress:   {analysis['progress_percent']:.1f}%")
        except Exception as e:
            print(f"  \033[93mCurve analysis failed: {e}\033[0m")

        # resolve creator from recent stream
        creator_str = recent_tokens.get(cmd, cmd)
        creator_pub = Pubkey.from_string(creator_str)

        print(f"  \033[96mBuying {cmd[:16]}...\033[0m")

        try:
            result = execute_buy(client, payer, mint_pub, creator_pub, jito_wallet)
            print(f"  \033[92m{result}\033[0m")
        except Exception as e:
            print(f"  \033[91mBuy failed: {e}\033[0m")

        print()


def print_header(payer, jito_wallet):
    mode = "JITO BUNDLE" if USE_JITO else "DIRECT SEND"
    bal = get_balance(payer.pubkey())

    print(f"\n\033[96m{'='*60}\033[0m")
    print(f"  \033[1mPUMP.FUN SNIPER\033[0m  |  Mode: {mode}")
    print(f"  Wallet:  {payer.pubkey()}")
    print(f"  Balance: {bal:.4f} SOL")

    if USE_JITO and jito_wallet:
        jbal = get_balance(jito_wallet.pubkey())
        print(f"  Jito:    {jito_wallet.pubkey()} ({jbal:.4f} SOL)")

    print(f"\n  Buy: {BUY_AMOUNT_TOKENS:,} tokens | Slippage: {SLIPPAGE_BPS/100}%", end="")
    if USE_JITO:
        print(f" | Tip: {JITO_TIP_LAMPORTS:,} lamports")
    else:
        print()

    print(f"\033[96m{'='*60}\033[0m")
    print(f"  Commands:")
    print(f"    <mint>          — analyze + buy token")
    print(f"    a <mint>        — analyze only (no buy)")
    print(f"    recent          — show last 10 tokens")
    print(f"    balance         — check wallet balance")
    print(f"    q               — quit")
    print(f"\033[96m{'='*60}\033[0m\n")


async def main():
    payer = load_wallet()
    jito_wallet = load_jito_wallet() if USE_JITO else None
    client = Client(RPC_URL)

    print_header(payer, jito_wallet)

    # Create callback that includes client for curve analysis
    async def token_callback(token):
        await on_new_token(token, client)

    await asyncio.gather(
        stream_tokens(token_callback),
        handle_input(payer, client, jito_wallet),
    )


if __name__ == "__main__":
    asyncio.run(main())
