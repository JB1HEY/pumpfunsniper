"""
Bonding Curve Analysis for Pump.fun

Reads on-chain bonding curve data and calculates:
- Current token price
- Liquidity (SOL in curve)
- Market cap
- Price impact for a given buy
- Optimal buy amounts
"""

from struct import unpack
from dataclasses import dataclass
from typing import Optional

from solana.rpc.api import Client
from solders.pubkey import Pubkey

from config import PUMP_PROGRAM, RPC_URL


# Pump.fun bonding curve constants
LAMPORTS_PER_SOL = 1_000_000_000
TOKEN_DECIMALS = 6
TOTAL_SUPPLY = 1_000_000_000 * (10 ** TOKEN_DECIMALS)  # 1B tokens

# Initial virtual reserves (pump.fun defaults)
INITIAL_VIRTUAL_TOKEN = 1_073_000_000 * (10 ** TOKEN_DECIMALS)
INITIAL_VIRTUAL_SOL = 30 * LAMPORTS_PER_SOL


@dataclass
class BondingCurveState:
    """Parsed bonding curve account state."""
    virtual_token_reserves: int
    virtual_sol_reserves: int
    real_token_reserves: int
    real_sol_reserves: int
    token_total_supply: int
    complete: bool

    @property
    def price_per_token(self) -> float:
        """Current price per token in SOL."""
        if self.virtual_token_reserves == 0:
            return 0
        return (self.virtual_sol_reserves / LAMPORTS_PER_SOL) / (self.virtual_token_reserves / (10 ** TOKEN_DECIMALS))

    @property
    def price_per_million(self) -> float:
        """Price for 1 million tokens in SOL."""
        return self.price_per_token * 1_000_000

    @property
    def liquidity_sol(self) -> float:
        """Real SOL liquidity in the curve."""
        return self.real_sol_reserves / LAMPORTS_PER_SOL

    @property
    def tokens_available(self) -> float:
        """Tokens remaining in bonding curve (in millions)."""
        return self.real_token_reserves / (10 ** TOKEN_DECIMALS) / 1_000_000

    @property
    def market_cap_sol(self) -> float:
        """Market cap in SOL based on current price."""
        return self.price_per_token * (TOTAL_SUPPLY / (10 ** TOKEN_DECIMALS))

    @property
    def progress_percent(self) -> float:
        """Bonding curve completion progress (0-100%)."""
        # Curve completes when ~79 SOL is raised
        target_sol = 79 * LAMPORTS_PER_SOL
        return min(100, (self.real_sol_reserves / target_sol) * 100)

    def calculate_buy_cost(self, token_amount: int) -> tuple[int, float]:
        """
        Calculate SOL cost to buy a specific token amount.
        Uses constant product formula: x * y = k

        Returns (cost_lamports, price_impact_percent)
        """
        if token_amount <= 0 or token_amount > self.virtual_token_reserves:
            return 0, 0

        # Constant product: k = virtual_sol * virtual_token
        k = self.virtual_sol_reserves * self.virtual_token_reserves

        # New token reserves after buy
        new_token_reserves = self.virtual_token_reserves - token_amount

        # New SOL reserves to maintain k
        new_sol_reserves = k // new_token_reserves

        # Cost is the difference
        cost_lamports = new_sol_reserves - self.virtual_sol_reserves

        # Calculate price impact
        avg_price = cost_lamports / token_amount
        spot_price = self.virtual_sol_reserves / self.virtual_token_reserves
        price_impact = ((avg_price / spot_price) - 1) * 100 if spot_price > 0 else 0

        return cost_lamports, price_impact

    def calculate_tokens_for_sol(self, sol_lamports: int) -> tuple[int, float]:
        """
        Calculate tokens received for a given SOL amount.

        Returns (token_amount, price_impact_percent)
        """
        if sol_lamports <= 0:
            return 0, 0

        # Constant product: k = virtual_sol * virtual_token
        k = self.virtual_sol_reserves * self.virtual_token_reserves

        # New SOL reserves after buy
        new_sol_reserves = self.virtual_sol_reserves + sol_lamports

        # New token reserves to maintain k
        new_token_reserves = k // new_sol_reserves

        # Tokens received
        tokens_out = self.virtual_token_reserves - new_token_reserves

        # Calculate price impact
        avg_price = sol_lamports / tokens_out if tokens_out > 0 else 0
        spot_price = self.virtual_sol_reserves / self.virtual_token_reserves
        price_impact = ((avg_price / spot_price) - 1) * 100 if spot_price > 0 else 0

        return tokens_out, price_impact

    def optimal_buy_for_impact(self, max_impact_percent: float) -> int:
        """
        Calculate maximum token amount for a given price impact tolerance.

        Returns token amount (raw, with decimals)
        """
        # Binary search for optimal amount
        low, high = 0, self.virtual_token_reserves
        result = 0

        while low <= high:
            mid = (low + high) // 2
            _, impact = self.calculate_buy_cost(mid)

            if impact <= max_impact_percent:
                result = mid
                low = mid + 1
            else:
                high = mid - 1

        return result


def parse_bonding_curve(data: bytes) -> Optional[BondingCurveState]:
    """
    Parse bonding curve account data.

    Account layout (pump.fun):
    - 8 bytes: discriminator
    - 8 bytes: virtual_token_reserves (u64)
    - 8 bytes: virtual_sol_reserves (u64)
    - 8 bytes: real_token_reserves (u64)
    - 8 bytes: real_sol_reserves (u64)
    - 8 bytes: token_total_supply (u64)
    - 1 byte: complete (bool)
    """
    if len(data) < 49:  # 8 + 8*5 + 1
        return None

    try:
        # Skip 8-byte discriminator
        offset = 8

        virtual_token = unpack("<Q", data[offset:offset+8])[0]
        offset += 8

        virtual_sol = unpack("<Q", data[offset:offset+8])[0]
        offset += 8

        real_token = unpack("<Q", data[offset:offset+8])[0]
        offset += 8

        real_sol = unpack("<Q", data[offset:offset+8])[0]
        offset += 8

        total_supply = unpack("<Q", data[offset:offset+8])[0]
        offset += 8

        complete = data[offset] != 0

        return BondingCurveState(
            virtual_token_reserves=virtual_token,
            virtual_sol_reserves=virtual_sol,
            real_token_reserves=real_token,
            real_sol_reserves=real_sol,
            token_total_supply=total_supply,
            complete=complete,
        )
    except Exception:
        return None


def get_bonding_curve_state(client: Client, mint: Pubkey) -> Optional[BondingCurveState]:
    """Fetch and parse bonding curve state for a mint."""
    # Derive bonding curve PDA
    bonding_curve, _ = Pubkey.find_program_address(
        [b"bonding-curve", bytes(mint)], PUMP_PROGRAM
    )

    # Fetch account data
    resp = client.get_account_info(bonding_curve)
    if resp.value is None:
        return None

    return parse_bonding_curve(bytes(resp.value.data))


def analyze_token(client: Client, mint: Pubkey, buy_amount: int = 10_000_000) -> dict:
    """
    Full analysis of a token's bonding curve.

    Returns dict with all metrics, or None if curve not found.
    """
    state = get_bonding_curve_state(client, mint)
    if state is None:
        return None

    # Calculate cost for the specified buy amount
    buy_tokens = buy_amount * (10 ** TOKEN_DECIMALS)
    cost_lamports, impact = state.calculate_buy_cost(buy_tokens)

    # Calculate optimal buy for 5% impact
    optimal_tokens = state.optimal_buy_for_impact(5.0)
    optimal_cost, _ = state.calculate_buy_cost(optimal_tokens)

    return {
        "state": state,
        "price_per_token": state.price_per_token,
        "price_per_million": state.price_per_million,
        "liquidity_sol": state.liquidity_sol,
        "market_cap_sol": state.market_cap_sol,
        "tokens_available_millions": state.tokens_available,
        "progress_percent": state.progress_percent,
        "complete": state.complete,
        "buy_cost_sol": cost_lamports / LAMPORTS_PER_SOL,
        "buy_impact_percent": impact,
        "optimal_tokens_5pct": optimal_tokens / (10 ** TOKEN_DECIMALS),
        "optimal_cost_sol": optimal_cost / LAMPORTS_PER_SOL,
    }


def print_analysis(analysis: dict, buy_amount: int = 10_000_000):
    """Pretty print token analysis."""
    if analysis is None:
        print("  \033[91mBonding curve not found\033[0m")
        return

    if analysis["complete"]:
        print("  \033[93m⚠ CURVE COMPLETE - Token graduated to Raydium\033[0m")
        return

    print(f"\n  \033[96m{'─'*50}\033[0m")
    print(f"  \033[1mBONDING CURVE ANALYSIS\033[0m")
    print(f"  \033[96m{'─'*50}\033[0m")

    print(f"  Price:        \033[93m{analysis['price_per_million']:.6f} SOL\033[0m / 1M tokens")
    print(f"  Market Cap:   {analysis['market_cap_sol']:.2f} SOL")
    print(f"  Liquidity:    {analysis['liquidity_sol']:.4f} SOL")
    print(f"  Available:    {analysis['tokens_available_millions']:.2f}M tokens")
    print(f"  Progress:     {analysis['progress_percent']:.1f}% to graduation")

    print(f"\n  \033[1mBuy {buy_amount:,} tokens:\033[0m")
    print(f"    Cost:       \033[92m{analysis['buy_cost_sol']:.6f} SOL\033[0m")
    print(f"    Impact:     {analysis['buy_impact_percent']:.2f}%")

    print(f"\n  \033[1mOptimal buy (≤5% impact):\033[0m")
    print(f"    Tokens:     {analysis['optimal_tokens_5pct']:,.0f}")
    print(f"    Cost:       {analysis['optimal_cost_sol']:.6f} SOL")

    print(f"  \033[96m{'─'*50}\033[0m\n")
