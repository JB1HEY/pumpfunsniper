from solders.pubkey import Pubkey

# -- RPC --
HELIUS_API_KEY = "YOUR_API_KEY"
RPC_URL = f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"
WSS_URL = f"wss://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"

# -- buy settings --
BUY_AMOUNT_TOKENS = 10_000_000
BUY_DECIMALS_MULT = 1_000_000
SLIPPAGE_BPS = 500
COMPUTE_UNITS = 400_000
COMPUTE_PRICE = 500_000

# -- jito --
USE_JITO = True
JITO_TIP_LAMPORTS = 10_000
JITO_URL = "https://mainnet.block-engine.jito.wtf/api/v1"
JITO_TIP_ACCOUNT = Pubkey.from_string("96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5")

# -- pump.fun program addresses --
PUMP_PROGRAM = Pubkey.from_string("6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P")
FEE_RECIPIENT = Pubkey.from_string("62qc2CNXwrYqQScmEdiZFFAnJR262PxWEuNQtxfafNgV")
EVENT_AUTHORITY = Pubkey.from_string("Ce6TQqeHC9p8KetsN6JsjHK7UTZk7nasjjnr7XxXp9F1")
METAPLEX = Pubkey.from_string("metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s")

# -- instruction discriminators --
BUY_DISC = bytes([102, 6, 61, 18, 1, 218, 235, 234])

# -- known program keys (for filtering in stream) --
from solders.system_program import ID as SYS_PROGRAM_ID
from spl.token.constants import TOKEN_PROGRAM_ID, ASSOCIATED_TOKEN_PROGRAM_ID
from solders.sysvar import RENT as SYSVAR_RENT_PUBKEY

KNOWN_KEYS = {
    str(PUMP_PROGRAM), str(SYS_PROGRAM_ID), str(TOKEN_PROGRAM_ID),
    str(ASSOCIATED_TOKEN_PROGRAM_ID), str(SYSVAR_RENT_PUBKEY),
    str(FEE_RECIPIENT), str(EVENT_AUTHORITY), str(METAPLEX),
    "11111111111111111111111111111111",
    "SysvarRent111111111111111111111111111111111",
    "ComputeBudget111111111111111111111111111111",
}
