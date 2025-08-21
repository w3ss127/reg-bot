import asyncio
import math
import time
from datetime import timedelta, datetime
from bittensor import Balance
from bittensor_wallet import Wallet
from bittensor.core.async_subtensor import AsyncSubtensor
from bittensor.core.metagraph import AsyncMetagraph
from bittensor.core.config import Config
from dotenv import load_dotenv
import os

load_dotenv()

REGISTER_COST_LIMIT = Balance(float(os.getenv("REGISTER_COST_LIMIT")))
WALLET_PWD = os.getenv("WALLET_PASSWORD")

pure_proxied = "5CPRnVYifV1xh13Fc44rTT8bTRDxhXZuu8RwyUkea7t4iGdY"

async def wait_until_timestamp(timestamp):
    while datetime.now().timestamp() <= timestamp.timestamp():
        await asyncio.sleep(0.5)


async def get_block_timestamp(subtensor, block_number):
    """Get timestamp for a specific block"""
    try:
        block_hash = await subtensor.substrate.get_block_hash(block_number)
        block_data = await subtensor.substrate.get_block(block_hash)
        
        # Handle different possible block data structures
        extrinsics = None
        if isinstance(block_data, dict):
            if 'block' in block_data:
                extrinsics = block_data['block'].get('extrinsics', [])
            elif 'extrinsics' in block_data:
                extrinsics = block_data['extrinsics']
        
        # Extract timestamp from block extrinsics if available
        if extrinsics:
            for extrinsic in extrinsics:
                try:
                    # Check various possible extrinsic structures
                    call_info = None
                    if isinstance(extrinsic, dict):
                        if 'call' in extrinsic:
                            call_info = extrinsic['call']
                        elif 'method' in extrinsic:
                            call_info = extrinsic['method']
                    
                    if call_info:
                        module_name = call_info.get('call_module') or call_info.get('section') or call_info.get('pallet')
                        function_name = call_info.get('call_function') or call_info.get('method') or call_info.get('call')
                        
                        if module_name == 'Timestamp' and function_name == 'set':
                            args = call_info.get('call_args') or call_info.get('args') or call_info.get('call_params')
                            if args:
                                timestamp_ms = args.get('now') or args.get('moment')
                                if timestamp_ms:
                                    return datetime.fromtimestamp(timestamp_ms / 1000)
                except Exception as ex_error:
                    continue  # Skip this extrinsic and try the next one
        
        # Fallback: estimate timestamp based on current time and block difference
        current_time = datetime.now()
        current_block = await subtensor.get_current_block()
        block_diff = current_block - block_number
        estimated_time = current_time - timedelta(seconds=block_diff * 12)  # 12 seconds per block
        return estimated_time
        
    except Exception as e:
        print(f"Error getting block timestamp: {e}")
        # Fallback: estimate based on current time (assuming 12 second block time)
        current_time = datetime.now()
        try:
            current_block = await subtensor.get_current_block()
            block_diff = current_block - block_number
            estimated_time = current_time - timedelta(seconds=block_diff * 12)
            return estimated_time
        except:
            # Ultimate fallback to current time
            return current_time


async def register_single_miner(subtensor, wallet, netuid, idx, block_id):
    try:
        print(f"{idx} Start track time: {time.time()}")

        print(
            f"{idx} Registering hotkey {wallet.hotkey.ss58_address} to netuid {netuid} ..."
        )
        print(f"{idx} Current block number: {block_id}")
        
        # Uncomment if you want to check registration cost
        # block_hash = await subtensor.substrate.get_block_hash(block_id)
        # current_register_rao = await subtensor.get_hyperparameter(
        #     param_name="Burn", netuid=netuid, block_hash=block_hash
        # )
        # current_register_cost = (
        #     Balance.from_rao(int(current_register_rao))
        #     if current_register_rao
        #     else Balance(0)
        # )

        # if current_register_cost > REGISTER_COST_LIMIT:
        #     print(
        #         f"Register costs over the limit {current_register_cost} > {REGISTER_COST_LIMIT}"
        #     )
        #     return

        call = await subtensor.substrate.compose_call(
            call_module="SubtensorModule",
            call_function="burned_register",
            call_params={
                "netuid": netuid,
                "hotkey": wallet.hotkey.ss58_address,
            },
        )

        force_batch_call = await subtensor.substrate.compose_call(
            call_module="Utility",
            call_function="force_batch",
            call_params={"calls": [call]},
        )

        proxy_call = await subtensor.substrate.compose_call(
            call_module="Proxy",
            call_function="proxy",
            call_params={
                "real": pure_proxied,
                "delegate": wallet.coldkey.ss58_address,
                "force_proxy_type": "Any",
                "call": force_batch_call,
            },
        )

        signing_keypair = getattr(wallet, "coldkey")

        extrinsic_data = {
            "call": proxy_call,
            "keypair": signing_keypair,
            "era": {"period": 2, "current": block_id - 1},
            "tip": 100_000,
            # "nonce": nonce,  # Uncomment if nonce is needed
        }

        print(f"{idx} Prepare1 track time: {time.time()}")
        extrinsic = await subtensor.substrate.create_signed_extrinsic(**extrinsic_data)
        print(f"{idx} Prepare2 track time: {time.time()}")

        while True:
            current_time = time.time() * 1000
            if (5 <= (current_time - 1751585076000) % 12000 < 100):
                print(f"{idx} Send track time: {current_time}")
                response = await subtensor.substrate.submit_extrinsic(
                    extrinsic,
                    wait_for_inclusion=False,
                    wait_for_finalization=False,
                )
                print(f"{idx} End track time: {time.time()}")
                break

    except Exception as e:
        print(
            f"{idx} Error registering hotkey {wallet.hotkey.ss58_address} to netuid {netuid}: {e}"
        )


async def register_miner(wallets, network, netuid):
    subtensor = AsyncSubtensor(network="finney")
    metagraph = AsyncMetagraph(subtensor=subtensor, netuid=netuid, lite=False)
    await metagraph.sync()

    current_block_number = await subtensor.get_current_block()
    hyperparams = await subtensor.get_subnet_hyperparameters(netuid=netuid)
    metagraph_info = await subtensor.get_metagraph_info(netuid=netuid)
    registration_block = metagraph_info.network_registered_at
    print(f"Current block number: {current_block_number}")
    print(f"Registration block: {registration_block}")
    
    last_adjustment_block = await subtensor.substrate.query(
        "SubtensorModule", "LastAdjustmentBlock", [netuid]
    )
    next_registration_block = (
        last_adjustment_block.value + hyperparams.adjustment_interval
    )
    print(f"Last update block: {last_adjustment_block.value}")
    print(f"Next update block: {next_registration_block}")
    
    # Get current block timestamp using the fixed function
    current_block_timestamp = await get_block_timestamp(subtensor, current_block_number)
    current_time_ms = int(time.time() * 1000)
    block_time_ms = int(current_block_timestamp.timestamp() * 1000)
    time_diff = time.time() - current_block_timestamp.timestamp()
    
    print(f"Time: {block_time_ms} {current_time_ms} {time_diff}")
    
    next_update_timestamp = current_block_timestamp + timedelta(
        seconds=12 * (
            last_adjustment_block.value
            + hyperparams.adjustment_interval
            - current_block_number
        )
    )
    print(f"Current timestamp: {datetime.now()}")
    print(f"Current block timestamp: {current_block_timestamp}")
    print(f"Next update timestamp: {next_update_timestamp}")

    async def on_new_block(block):
        block_number = block["header"]["number"]
        print(f"New block received: {block_number} {datetime.now()}", end="\r")
        
        if block_number >= next_registration_block - 2:
            idx = block_number - next_registration_block + 2
            if idx < len(wallets):  # Make sure we don't exceed wallet array bounds
                await register_single_miner(
                    subtensor=subtensor,
                    wallet=wallets[idx],
                    netuid=netuid,
                    idx=idx,
                    block_id=block_number
                )
                if idx == 2:  # After processing 3 wallets (idx 0, 1, 2)
                    # Encrypt wallets after registration
                    for wallet in wallets:
                        try:
                            wallet.coldkey_file.encrypt(WALLET_PWD)
                        except Exception as e:
                            print(f"Error encrypting wallet {wallet.name}: {e}")
                    return True

    await subtensor.substrate.subscribe_block_headers(on_new_block)


def main():
    try:
        netuid = int(os.getenv("NETUID"))
        print(f"Registering miners for netuid: {netuid}")

        WALLET_PATH = "~/.bittensor/wallets"
        COLD_KEY = os.getenv("COLD_KEY")

        wallets = [
            Wallet(name="sn120_mine", hotkey="nhtk_4", path=WALLET_PATH),
            Wallet(name="sn120_mine", hotkey="nhtk_5", path=WALLET_PATH),
            Wallet(name="sn120_mine", hotkey="nhtk_6", path=WALLET_PATH),
        ]
        
        # Decrypt wallets
        for wallet in wallets:
            try:
                wallet.coldkey_file.decrypt(WALLET_PWD)
            except Exception as e:
                print(f"Error decrypting wallet {wallet.name}: {e}")
                return
        
        asyncio.run(register_miner(wallets, "finney", netuid))
        
    except Exception as e:
        print(f"Error in main: {e}")


if __name__ == "__main__":
    main()