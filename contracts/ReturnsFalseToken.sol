// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {TestToken} from "./TestToken.sol";

/// @notice Returns false instead of reverting, so the transaction still succeeds.
contract ReturnsFalseToken is TestToken {
    constructor() TestToken("Quiet Dollar", "QUSD") {}

    function transfer(address to, uint256 amount) public override returns (bool) {
        if (balanceOf[msg.sender] < amount) return false;
        return super.transfer(to, amount);
    }
}
