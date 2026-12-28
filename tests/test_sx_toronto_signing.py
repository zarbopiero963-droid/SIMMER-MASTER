"""Signatures of the Toronto test network, offline. Expected values were made with eth-account 0.14.0.

The keys are the numbers 1, 2 and 3: public by definition, never an account of anyone.
"""
import copy
import pickle
import unittest
from hashlib import sha3_256

from simmer_master.multiprovider import sx_toronto_signing as signing
from simmer_master.multiprovider.sx_toronto_signing import (
    SigningError, TorontoLimits, TorontoOrder, TorontoSigner, keccak256,
)

VECTORS = (
    (1, 1000000, 50000000000000000000, 1, 1798500000, True, "0x7E5F4552091A69125d5DfCb7b8C2659029395Bdf",
     "0x8bc14ef8be980d6352bc481448228ad6751fb700e181e79afd3634ae88a2e207",
     "0x797ff8045a316b9acd4fc9faa23bfe1703690fb886a714fcbca55899b81b3439"
     "711e326fbaf10fe38a87cd7bd9286f6b4a433520d26a46171a47ce78fc7afc0e1c"),
    (2, 2500000, 40125000000000000000, 115792089237316195423570985008687907853269984665640564039457584007913129639935, 1798500001, False, "0x2B5AD5c4795c026514f8317c7a215E218DcCD6cF",
     "0x8d7c1666822e6e058462c10085fbc9599a63907f336215e63675c7353eeced56",
     "0x8e775892a94fd317b8db7d6a00b310eb782fa125fa0d86e72d43f2d28120902b"
     "1c98de444b5f95e4c92754fc2c3df6001584461035ba0b08a29c53d6c1c11f1e1b"),
    (3, 1000000000, 100000000000000000, 12345, 1798500002, True, "0x6813Eb9362372EEF6200f3b1dbC3f819671cBA69",
     "0xe54bad5194bada8448bf3534f5e95416dcd0d97c896911d5e074ccfa7a9e9502",
     "0x9b614941012c89009d85c52331abfd3a069345cff09f9f725a93ee4c51d4a34d"
     "56ea58a86c4799e063963e606c2184ab09c5ccbe6f308f22c9a258eb844354251c"),
)
METADATA = {
    "chainId": 79479957,
    "domain": {"name": "OBv3 Escrow", "version": "1", "chainId": 79479957, "verifyingContract": signing.ESCROW},
    "activeAsset": {"symbol": "USDC", "baseToken": signing.BASE_TOKEN, "escrowAddress": signing.ESCROW, "decimals": 6},
    "oddsLadderStepSize": 125,
    "limits": {"orderSizeMinimumBaseUnits": "1000000", "minRestingOrderSizeBaseUnits": "100000"},
    "bettingDelay": {"liveMsDefault": 5000, "pregameMsDefault": 0, "sportIdToMs": {"5": 3000}},
}


def signer(number):
    return TorontoSigner(number.to_bytes(32, "big"))


def order(number, stake, odds, salt, expiry, one, maker, /, **changes):
    return TorontoOrder(**({"market_hash": "0x" + f"{number:02x}" * 32, "stake": stake, "percentage_odds": odds,
                            "salt": salt, "expiry_s": expiry, "maker": maker, "outcome_one": one} | changes))


def metadata(**changes):
    data = copy.deepcopy(METADATA)
    for path, value in changes.items():
        *parents, last = path.split("__")
        target = data
        for name in parents:
            target = target[name]
        target[last] = value
    return data


class SigningTests(unittest.TestCase):
    def code(self, code, call, *args, **kwargs):
        with self.assertRaises(SigningError) as caught:
            call(*args, **kwargs)
        self.assertEqual(str(caught.exception), code)

    def test_reference_vectors(self):
        for number, *fields, order_id, signature in VECTORS:
            with self.subTest(number=number):
                item = order(number, *fields)
                self.assertEqual((signer(number).address, item.order_id, signer(number).sign(item)),
                                 (item.maker.lower(), order_id, signature))

    def test_keccak_is_not_sha3(self):
        self.assertEqual(keccak256(b"").hex(), "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")
        self.assertEqual(keccak256(b"abc").hex(), "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45")
        self.assertNotEqual(keccak256(b"abc"), sha3_256(b"abc").digest())
        # The block boundary is where the padding of a hand-written hash goes wrong.
        for size, expected in (
                (135, "34367dc248bbd832f4e3e69dfaac2f92638bd0bbd18f2912ba4ef454919cf446"),
                (136, "a6c4d403279fe3e0af03729caada8374b5ca54d8065329a3ebcaeb4b60aa386e"),
                (137, "d869f639c7046b4929fc92a4d988a8b22c55fbadb802c0c66ebcd484f1915f39"),
        ):
            self.assertEqual(keccak256(b"a" * size).hex(), expected)

    def test_every_field_changes_the_order_id(self):
        base = VECTORS[0][:-2]
        changed = {order(*base, **change).order_id for change in (
            {}, {"market_hash": "0x" + "02" * 32}, {"stake": 1000001}, {"percentage_odds": 5 * 10**19 + 1},
            {"salt": 2}, {"expiry_s": 1798500001}, {"maker": VECTORS[1][6]}, {"outcome_one": False})}
        self.assertEqual(len(changed), 8)

    def test_only_its_own_toronto_order(self):
        item = order(*VECTORS[0][:-2])
        self.code("MAKER_MISMATCH", signer(2).sign, item)
        for other in (None, {}, b"x" * 32, item.digest(), "0x00"):
            self.code("ORDER_INVALID", signer(1).sign, other)
        # Nobody can hand over another network: neither the order nor the signer takes one.
        self.assertEqual(set(TorontoOrder.__slots__), {"market_hash", "stake", "percentage_odds", "salt", "expiry_s",
                                                       "maker", "outcome_one"})

    def test_malformed_orders(self):
        base = VECTORS[0][:-2]
        for change in ({"market_hash": "0x12"}, {"market_hash": None}, {"maker": "0x" + "g" * 40}, {"maker": b"x"},
                       {"outcome_one": 1}):
            with self.subTest(change=change):
                self.code("ORDER_INVALID", order, *base, **change)
        for change in ({"stake": 0}, {"stake": True}, {"stake": "1"}, {"percentage_odds": 0}, {"percentage_odds": 10**20},
                       {"salt": 0}, {"salt": 2**256}, {"expiry_s": 1798500000000}, {"expiry_s": 0}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                order(*base, **change)

    def test_the_key_stays_inside(self):
        for secret in (b"", b"\0" * 32, b"\xff" * 32, "1" * 32, bytearray(32), None):
            self.code("KEY_INVALID", TorontoSigner, secret)
        item = TorontoSigner(b"\x07" * 32)
        self.assertEqual((repr(item), str(item)), ("TorontoSigner(<hidden>)",) * 2)
        for leak in (pickle.dumps, copy.copy, copy.deepcopy):
            self.code("KEY_NOT_EXPORTABLE", leak, item)

    def test_metadata_of_another_network_is_refused(self):
        self.assertEqual(TorontoLimits.from_metadata(METADATA), TorontoLimits(125, 1000000, 100000))
        mainnet_escrow = "0x890482680C3a0116aBB003B17e7D694D13a6c1eB"
        for change in ({"chainId": 4162, "domain__chainId": 4162}, {"domain__chainId": 4162}, {"chainId": 4162},
                       {"domain__verifyingContract": mainnet_escrow, "activeAsset__escrowAddress": mainnet_escrow},
                       {"activeAsset__escrowAddress": mainnet_escrow}, {"domain__name": "Other"}, {"domain__version": "2"},
                       {"activeAsset__baseToken": "0x6629Ce1Cf35Cc1329ebB4F63202F3f197b3F050B"},
                       {"activeAsset__decimals": 18}, {"chainId": 79479957.0}):
            with self.subTest(change=change):
                self.code("NOT_TORONTO", TorontoLimits.from_metadata, metadata(**change))
        for data in (None, {}, metadata(domain=None), metadata(oddsLadderStepSize=0), metadata(oddsLadderStepSize="125"),
                     metadata(limits__orderSizeMinimumBaseUnits=1000000), metadata(limits__orderSizeMinimumBaseUnits="0"),
                     metadata(limits__orderSizeMinimumBaseUnits="-1"),
                     metadata(limits={"orderSizeMinimumBaseUnits": "1000000"}),
                     metadata(limits__minRestingOrderSizeBaseUnits="0")):
            with self.subTest(data=data):
                self.code("METADATA_INVALID", TorontoLimits.from_metadata, data)

    def test_minimum_and_ladder(self):
        limits = TorontoLimits(125, 1000000, 100000)
        for odds in (40 * 10**18, 40125 * 10**15, 10**17, 999 * 10**17):
            limits.check(1000000, odds, 100000)
        self.code("ODDS_NOT_ON_LADDER", limits.check, 1000000, 401 * 10**17, 100000)
        self.code("STAKE_BELOW_MINIMUM", limits.check, 999999, 40 * 10**18, 100000)
        for resting in (1, 100001):
            self.code("MIN_RESTING_MISMATCH", limits.check, 1000000, 40 * 10**18, resting)


if __name__ == "__main__":
    unittest.main()
