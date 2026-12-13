// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {TestToken} from "./TestToken.sol";

/// @notice Keeps 1% of every transfer.
contract FeeOnTransferToken is TestToken {
    uint256 public constant FEE_BPS = 100;

    constructor() TestToken("Fee Dollar", "FUSD") {}

    function _move(address from, address to, uint256 amount) internal override {
        uint256 fee = (amount * FEE_BPS) / 10_000;
        super._move(from, address(this), fee);
        super._move(from, to, amount - fee);
    }
}
