import base64
import json
from struct import pack

from solana.rpc.api import Client
from solana.rpc.types import TxOpts
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.hash import Hash
from solders.message import MessageV0
from solders.transaction import VersionedTransaction
from solders.instruction import AccountMeta, Instruction as TransactionInstruction
from solders.system_program import ID as SYS_PROGRAM_ID, TransferParams, transfer
from solders.compute_budget import set_compute_unit_limit, set_compute_unit_price
from spl.token.constants import TOKEN_PROGRAM_ID
from spl.token.instructions import create_associated_token_account
from jito_py_rpc import JitoJsonRpcSDK

from config import (
    PUMP_PROGRAM, FEE_RECIPIENT, EVENT_AUTHORITY, BUY_DISC,
    BUY_AMOUNT_TOKENS, BUY_DECIMALS_MULT, SLIPPAGE_BPS,
    COMPUTE_UNITS, COMPUTE_PRICE,
    USE_JITO, JITO_URL, JITO_TIP_ACCOUNT, JITO_TIP_LAMPORTS,
)
from pdas import derive_pdas
from bonding_curve import get_bonding_curve_state


def build_buy_tx(
    client: Client,
    payer: Keypair,
    mint: Pubkey,
    creator: Pubkey,
    token_amount: int = BUY_AMOUNT_TOKENS,
    slippage: int = SLIPPAGE_BPS,
) -> tuple[VersionedTransaction, any]:
    """
    Build a pump.fun buy transaction.
    Uses bonding curve analysis for precise cost calculation.
    Returns (signed tx, blockhash).
    """
    pdas = derive_pdas(mint, payer.pubkey(), creator)

    ixs = [
        set_compute_unit_limit(COMPUTE_UNITS),
        set_compute_unit_price(COMPUTE_PRICE),
    ]

    # create ATA if needed
    if client.get_account_info(pdas["assoc_user"]).value is None:
        ixs.append(create_associated_token_account(
            payer.pubkey(), payer.pubkey(), mint
        ))

    # buy instruction — matches pump.fun program layout
    amount = token_amount * BUY_DECIMALS_MULT

    # Calculate precise max cost using bonding curve analysis
    curve_state = get_bonding_curve_state(client, mint)
    if curve_state:
        # Use actual curve math for precise cost
        exact_cost, _ = curve_state.calculate_buy_cost(amount)
        # Add slippage buffer
        max_cost = (exact_cost * (10000 + slippage)) // 10000
    else:
        # Fallback to estimate if curve fetch fails
        max_cost = (amount * (10000 + slippage)) // 10000

    buy_data = BUY_DISC + pack("<Q", amount) + pack("<Q", max_cost)

    buy_ix = TransactionInstruction(
        program_id=PUMP_PROGRAM,
        data=buy_data,
        accounts=[
            AccountMeta(pdas["global"], is_signer=False, is_writable=True),
            AccountMeta(FEE_RECIPIENT, is_signer=False, is_writable=True),
            AccountMeta(mint, is_signer=False, is_writable=False),
            AccountMeta(pdas["bonding_curve"], is_signer=False, is_writable=True),
            AccountMeta(pdas["assoc_bonding"], is_signer=False, is_writable=True),
            AccountMeta(pdas["assoc_user"], is_signer=False, is_writable=True),
            AccountMeta(payer.pubkey(), is_signer=True, is_writable=True),
            AccountMeta(SYS_PROGRAM_ID, is_signer=False, is_writable=False),
            AccountMeta(TOKEN_PROGRAM_ID, is_signer=False, is_writable=False),
            AccountMeta(pdas["creator_vault"], is_signer=False, is_writable=True),
            AccountMeta(EVENT_AUTHORITY, is_signer=False, is_writable=False),
            AccountMeta(PUMP_PROGRAM, is_signer=False, is_writable=False),
        ],
    )
    ixs.append(buy_ix)

    blockhash = client.get_latest_blockhash().value.blockhash
    msg = MessageV0.try_compile(
        payer.pubkey(), ixs, [], Hash.from_string(str(blockhash))
    )
    tx = VersionedTransaction(msg, [payer])
    return tx, blockhash


def send_jito_bundle(
    buy_tx: VersionedTransaction,
    blockhash,
    jito_wallet: Keypair,
) -> dict:
    """Bundle buy tx with a jito tip and send."""
    jito = JitoJsonRpcSDK(url=JITO_URL)

    tip_ix = transfer(TransferParams(
        from_pubkey=jito_wallet.pubkey(),
        to_pubkey=JITO_TIP_ACCOUNT,
        lamports=JITO_TIP_LAMPORTS,
    ))
    tip_msg = MessageV0.try_compile(
        jito_wallet.pubkey(), [tip_ix], [],
        Hash.from_string(str(blockhash))
    )
    tip_tx = VersionedTransaction(tip_msg, [jito_wallet])

    bundle = [
        base64.b64encode(bytes(tip_tx)).decode(),
        base64.b64encode(bytes(buy_tx)).decode(),
    ]
    return jito.send_bundle(bundle)


def send_direct(client: Client, tx: VersionedTransaction):
    """Send transaction directly to RPC."""
    return client.send_transaction(tx, opts=TxOpts(skip_preflight=True))


def execute_buy(
    client: Client,
    payer: Keypair,
    mint: Pubkey,
    creator: Pubkey,
    jito_wallet: Keypair = None,
) -> str:
    """
    Full buy flow: build tx, send via jito or direct.
    Returns result string for display.
    """
    tx, blockhash = build_buy_tx(client, payer, mint, creator)

    if USE_JITO and jito_wallet:
        result = send_jito_bundle(tx, blockhash, jito_wallet)
        return f"Jito bundle sent: {json.dumps(result, indent=2)}"
    else:
        sig = send_direct(client, tx)
        return f"TX sent: {sig.value}\nhttps://solscan.io/tx/{sig.value}"
