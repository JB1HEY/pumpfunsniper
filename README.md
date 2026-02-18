# Pump.fun Sniper Bot

A Solana sniping bot built with `solana-py` and `solders` for real-time detection and purchase of newly launched tokens on Pump.fun. Streams new token creates via WebSocket, analyzes on-chain bonding curve data to calculate precise costs, and executes buy transactions with optional Jito MEV protection.

## Tech Stack

- **Python 3.10+**
- **solana-py** — Solana RPC client (synchronous)
- **solders** — Rust-based transaction serialization
- **websockets** — Async WebSocket streaming
- **jito-py-rpc** — Jito block engine SDK

## Features

- **WebSocket token streaming** — Subscribes to Pump.fun program logs via Helius, detects `Instruction: Create` events
- **On-chain bonding curve analysis** — Fetches and parses curve account data to calculate price, liquidity, market cap, and price impact
- **Precise cost calculation** — Uses constant product AMM formula (`x * y = k`) to compute exact buy cost before transaction
- **Automatic ATA creation** — Checks if user's Associated Token Account exists, creates it in the same transaction if needed
- **Jito bundle support** — Bundles tip transaction with buy transaction for MEV protection
- **Concurrent I/O** — Async event loop runs WebSocket streaming and terminal input handling simultaneously

## What This Bot Does NOT Do

- **Auto-buy** — You manually decide which tokens to snipe by pasting the mint address
- **Fully async RPC** — Uses synchronous `Client` for RPC calls (runs in executor, does not block the event loop)
- **Sell transactions** — Buy only; no sell functionality

## Project Structure

```
pumpfunsniper/
├── config.py          # RPC URLs, program addresses, buy settings
├── wallet.py          # Loads keys from keys.txt, checks balances
├── pdas.py            # Derives PDAs: global, bonding_curve, creator_vault, ATAs
├── bonding_curve.py   # Fetches curve account, parses data, calculates prices
├── buy.py             # Builds buy TX, sends via Jito or direct RPC
├── stream.py          # WebSocket subscription to Pump.fun logs
├── sniper.py          # Main entrypoint, runs async event loop
├── keys.txt           # Your private keys (DO NOT COMMIT)
└── requirements.txt   # Python dependencies
```

## Installation

```bash
cd pumpfunsniper
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Configuration

**1. Add your keys to `keys.txt`:**
```
wallet=YOUR_BASE58_PRIVATE_KEY
jito_wallet=YOUR_JITO_WALLET_KEY
```

**2. Set Helius API key in `config.py`:**
```python
HELIUS_API_KEY = "your-helius-api-key"
```

**3. Adjust settings in `config.py`:**

| Setting | Default | What It Does |
|---------|---------|--------------|
| `BUY_AMOUNT_TOKENS` | 10,000,000 | Number of tokens to buy per snipe |
| `SLIPPAGE_BPS` | 500 | Slippage buffer (500 = 5%) added to calculated cost |
| `COMPUTE_UNITS` | 400,000 | Compute unit limit for transaction |
| `COMPUTE_PRICE` | 500,000 | Priority fee in micro-lamports per compute unit |
| `USE_JITO` | True | If True, sends via Jito bundle; if False, sends direct to RPC |
| `JITO_TIP_LAMPORTS` | 10,000 | Tip amount for Jito validators |

## Usage

```bash
python sniper.py
```

**Commands:**

| Command | What It Does |
|---------|--------------|
| `<mint>` | Fetches bonding curve, shows analysis, executes buy |
| `a <mint>` | Fetches bonding curve, shows detailed analysis, does NOT buy |
| `recent` | Lists last 10 tokens detected from stream |
| `balance` | Queries and displays wallet SOL balance |
| `q` | Exits the program |

## How Each File Works

### `stream.py` — Token Detection
1. Opens WebSocket to `wss://mainnet.helius-rpc.com`
2. Sends `logsSubscribe` for Pump.fun program address
3. For each log received, checks if it contains `"Instruction: Create"`
4. Parses account keys from transaction, filters out known program addresses
5. First unknown key = mint address, second = creator address
6. Calls callback with `{mint, creator, signature, timestamp}`
7. Auto-reconnects on disconnect

### `bonding_curve.py` — Price Analysis
1. Derives bonding curve PDA: `seeds = ["bonding-curve", mint_bytes]`
2. Fetches account data via `client.get_account_info()`
3. Parses 49-byte structure:
   - Bytes 0-7: discriminator (skipped)
   - Bytes 8-15: `virtual_token_reserves` (u64)
   - Bytes 16-23: `virtual_sol_reserves` (u64)
   - Bytes 24-31: `real_token_reserves` (u64)
   - Bytes 32-39: `real_sol_reserves` (u64)
   - Bytes 40-47: `token_total_supply` (u64)
   - Byte 48: `complete` (bool)
4. Calculates metrics:
   - **Price**: `virtual_sol / virtual_token`
   - **Buy cost**: `k = sol * token; new_token = token - amount; cost = (k / new_token) - sol`
   - **Impact**: `(avg_price / spot_price - 1) * 100`
   - **Progress**: `real_sol / 79 SOL * 100`

### `pdas.py` — Address Derivation
Derives 5 addresses needed for buy transaction:
- `global`: `PDA(["global"], PUMP_PROGRAM)`
- `bonding_curve`: `PDA(["bonding-curve", mint], PUMP_PROGRAM)`
- `creator_vault`: `PDA(["creator-vault", creator], PUMP_PROGRAM)`
- `assoc_bonding`: ATA of bonding_curve for mint
- `assoc_user`: ATA of user wallet for mint

### `buy.py` — Transaction Building
1. Derives all PDAs
2. Adds compute budget instructions (limit + price)
3. Checks if user ATA exists; if not, adds create instruction
4. Fetches bonding curve state
5. Calculates exact cost using curve math, adds slippage buffer
6. Builds buy instruction with 12 accounts in exact order:
   ```
   [global, fee_recipient, mint, bonding_curve, assoc_bonding,
    assoc_user, payer, system_program, token_program,
    creator_vault, event_authority, pump_program]
   ```
7. Compiles as `MessageV0`, signs as `VersionedTransaction`
8. Sends via Jito bundle or direct RPC

### `sniper.py` — Main Loop
1. Loads wallets from `keys.txt`
2. Creates RPC client
3. Runs `asyncio.gather()` with two coroutines:
   - `stream_tokens()` — listens for new tokens
   - `handle_input()` — reads stdin in executor, processes commands
4. When user pastes mint: analyzes curve, builds TX, sends, prints result

## Bonding Curve Math

Pump.fun uses constant product AMM. The code calculates:

```python
# To buy `tokens_out` tokens:
k = virtual_sol_reserves * virtual_token_reserves
new_token_reserves = virtual_token_reserves - tokens_out
new_sol_reserves = k // new_token_reserves
cost_lamports = new_sol_reserves - virtual_sol_reserves

# Price impact:
spot_price = virtual_sol_reserves / virtual_token_reserves
avg_price = cost_lamports / tokens_out
price_impact_percent = (avg_price / spot_price - 1) * 100
```

## Security

- `keys.txt` is in `.gitignore` — never commit private keys
- Use a dedicated wallet with limited funds
- Bot does NOT auto-buy — you control every purchase
- Test with small amounts first

## Limitations

- No sell functionality
- No auto-sniping (filters, auto-buy on detection)
- Synchronous RPC calls (acceptable for single-user CLI)
- Requires Helius API key for WebSocket access

## License

MIT

## Disclaimer

Educational purposes only. Cryptocurrency trading involves significant financial risk. Not responsible for any losses. Use at your own risk.
