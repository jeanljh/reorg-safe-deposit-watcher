// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {TestToken} from "./TestToken.sol";

/// @notice Keeps 1% of every transfer, so the recipient gets less than the sender asked to send.
/// A watcher that trusts the requested amount over-credits.
contract FeeOnTransferToken is TestToken {
    uint256 public constant FEE_BPS = 100;

    constructor() TestToken("Fee Dollar", "FUSD") {}

    function _move(address from, address to, uint256 amount) internal override {
        uint256 fee = (amount * FEE_BPS) / 10_000;
        super._move(from, address(this), fee);
        super._move(from, to, amount - fee);
    }
}
