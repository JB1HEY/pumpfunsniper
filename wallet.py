import base58
from solders.keypair import Keypair
from solana.rpc.api import Client
from config import RPC_URL


def load_key(label, filename="keys.txt"):
    """Load a base58 key from keys.txt by label."""
    with open(filename, "r") as f:
        for line in f:
            if line.strip().startswith(label):
                return line.split("=", 1)[1].strip().strip('"')
    raise ValueError(f"'{label}' not found in {filename}")


def load_wallet() -> Keypair:
    """Load main trading wallet."""
    key = load_key("wallet")
    return Keypair.from_bytes(bytes(base58.b58decode(key)))


def load_jito_wallet() -> Keypair:
    """Load jito tip wallet. Falls back to main wallet."""
    try:
        key = load_key("jito_wallet")
        return Keypair.from_bytes(bytes(base58.b58decode(key)))
    except (ValueError, FileNotFoundError):
        return load_wallet()


def get_balance(pubkey) -> float:
    """Get SOL balance for a pubkey."""
    client = Client(RPC_URL)
    return client.get_balance(pubkey).value / 1e9
