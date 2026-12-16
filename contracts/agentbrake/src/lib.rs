#![no_std]
//! AgentBrake — a task-budget vault that puts a brake on AI-agent payments.
//!
//! The owner fences off funds for one task: a total cap, a per-transaction
//! cap, a recipient allowlist and an expiry. The full total is escrowed in
//! this contract at creation time. The agent can then pay, but every payment
//! is checked by the contract — expiry, allowlist, per-tx cap, total cap —
//! and only a payment that passes all four moves money and emits a
//! `Receipt` event. A payment that fails any check reverts with a typed
//! error and moves nothing; the failed transaction is the rejection record.

use soroban_sdk::{
    contract, contracterror, contractevent, contractimpl, contracttype, token, Address, Env, Vec,
};

#[cfg(test)]
mod test;

/// Keep budget entries alive well past a demo window (~29 days of ledgers).
const TTL_THRESHOLD: u32 = 100_000;
const TTL_EXTEND_TO: u32 = 500_000;

#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum Error {
    BudgetNotFound = 1,
    InvalidAmount = 2,
    InvalidConfig = 3,
    Expired = 4,
    NotAllowlisted = 5,
    PerTxCapExceeded = 6,
    TotalCapExceeded = 7,
    BudgetClosed = 8,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Budget {
    pub owner: Address,
    pub agent: Address,
    pub token: Address,
    pub total_cap: i128,
    pub per_tx_cap: i128,
    pub spent: i128,
    pub allowlist: Vec<Address>,
    pub expires_at: u64,
    pub closed: bool,
}

#[contracttype]
enum DataKey {
    NextId,
    Budget(u64),
}

#[contractevent]
pub struct BudgetCreated {
    #[topic]
    pub budget_id: u64,
    pub owner: Address,
    pub agent: Address,
    pub total_cap: i128,
    pub per_tx_cap: i128,
    pub expires_at: u64,
}

/// The on-chain receipt for an accepted payment.
#[contractevent]
pub struct Receipt {
    #[topic]
    pub budget_id: u64,
    #[topic]
    pub to: Address,
    pub amount: i128,
    pub spent_total: i128,
    pub remaining: i128,
}

#[contractevent]
pub struct BudgetClosed {
    #[topic]
    pub budget_id: u64,
    pub refunded: i128,
}

#[contract]
pub struct AgentBrake;

#[contractimpl]
impl AgentBrake {
    /// Create a task budget and escrow the full `total_cap` from the owner.
    /// Returns the new budget id.
    pub fn create_budget(
        env: Env,
        owner: Address,
        agent: Address,
        token: Address,
        total_cap: i128,
        per_tx_cap: i128,
        allowlist: Vec<Address>,
        expires_at: u64,
    ) -> Result<u64, Error> {
        if total_cap <= 0
            || per_tx_cap <= 0
            || per_tx_cap > total_cap
            || allowlist.is_empty()
            || expires_at <= env.ledger().timestamp()
        {
            return Err(Error::InvalidConfig);
        }
        owner.require_auth();

        // Escrow first: the agent can never spend unfenced money.
        token::Client::new(&env, &token).transfer(
            &owner,
            &env.current_contract_address(),
            &total_cap,
        );

        let budget_id: u64 = env
            .storage()
            .instance()
            .get(&DataKey::NextId)
            .unwrap_or(0);
        env.storage()
            .instance()
            .set(&DataKey::NextId, &(budget_id + 1));

        let budget = Budget {
            owner: owner.clone(),
            agent: agent.clone(),
            token,
            total_cap,
            per_tx_cap,
            spent: 0,
            allowlist,
            expires_at,
            closed: false,
        };
        Self::save(&env, budget_id, &budget);

        BudgetCreated {
            budget_id,
            owner,
            agent,
            total_cap,
            per_tx_cap,
            expires_at,
        }
        .publish(&env);

        Ok(budget_id)
    }

    /// Pay `amount` to `to` from a budget. Only the budget's agent may call
    /// this. All four checks must pass or the call reverts and nothing moves.
    /// Returns the cumulative amount spent from the budget.
    pub fn pay(env: Env, budget_id: u64, to: Address, amount: i128) -> Result<i128, Error> {
        let mut budget = Self::load(&env, budget_id)?;
        budget.agent.require_auth();

        if budget.closed {
            return Err(Error::BudgetClosed);
        }
        if amount <= 0 {
            return Err(Error::InvalidAmount);
        }
        // The four brake checks.
        if env.ledger().timestamp() > budget.expires_at {
            return Err(Error::Expired);
        }
        if !budget.allowlist.contains(&to) {
            return Err(Error::NotAllowlisted);
        }
        if amount > budget.per_tx_cap {
            return Err(Error::PerTxCapExceeded);
        }
        if budget.spent + amount > budget.total_cap {
            return Err(Error::TotalCapExceeded);
        }

        token::Client::new(&env, &budget.token).transfer(
            &env.current_contract_address(),
            &to,
            &amount,
        );
        budget.spent += amount;
        Self::save(&env, budget_id, &budget);

        Receipt {
            budget_id,
            to,
            amount,
            spent_total: budget.spent,
            remaining: budget.total_cap - budget.spent,
        }
        .publish(&env);

        Ok(budget.spent)
    }

    /// Close a budget and refund the unspent remainder to the owner.
    /// Returns the refunded amount.
    pub fn close_budget(env: Env, budget_id: u64) -> Result<i128, Error> {
        let mut budget = Self::load(&env, budget_id)?;
        budget.owner.require_auth();
        if budget.closed {
            return Err(Error::BudgetClosed);
        }

        let refunded = budget.total_cap - budget.spent;
        budget.closed = true;
        Self::save(&env, budget_id, &budget);

        if refunded > 0 {
            token::Client::new(&env, &budget.token).transfer(
                &env.current_contract_address(),
                &budget.owner,
                &refunded,
            );
        }

        BudgetClosed {
            budget_id,
            refunded,
        }
        .publish(&env);

        Ok(refunded)
    }

    pub fn get_budget(env: Env, budget_id: u64) -> Result<Budget, Error> {
        Self::load(&env, budget_id)
    }

    fn load(env: &Env, budget_id: u64) -> Result<Budget, Error> {
        env.storage()
            .persistent()
            .get(&DataKey::Budget(budget_id))
            .ok_or(Error::BudgetNotFound)
    }

    fn save(env: &Env, budget_id: u64, budget: &Budget) {
        let key = DataKey::Budget(budget_id);
        env.storage().persistent().set(&key, budget);
        env.storage()
            .persistent()
            .extend_ttl(&key, TTL_THRESHOLD, TTL_EXTEND_TO);
    }
}
