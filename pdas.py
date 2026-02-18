from solders.pubkey import Pubkey
from spl.token.instructions import get_associated_token_address
from config import PUMP_PROGRAM


def derive_pdas(mint: Pubkey, buyer: Pubkey, creator: Pubkey) -> dict:
    """Derive all PDAs needed for a pump.fun buy transaction."""
    global_pda, _ = Pubkey.find_program_address(
        [b"global"], PUMP_PROGRAM
    )
    bonding_curve, _ = Pubkey.find_program_address(
        [b"bonding-curve", bytes(mint)], PUMP_PROGRAM
    )
    creator_vault, _ = Pubkey.find_program_address(
        [b"creator-vault", bytes(creator)], PUMP_PROGRAM
    )
    assoc_bonding = get_associated_token_address(bonding_curve, mint)
    assoc_user = get_associated_token_address(buyer, mint)

    return {
        "global": global_pda,
        "bonding_curve": bonding_curve,
        "assoc_bonding": assoc_bonding,
        "assoc_user": assoc_user,
        "creator_vault": creator_vault,
    }
