use super::*;
use soroban_sdk::{
    testutils::{Address as _, Events as _, Ledger as _},
    token, vec, Address, Env,
};

const NOW: u64 = 1_000;

struct Fixture {
    env: Env,
    contract_id: Address,
    client: AgentBrakeClient<'static>,
    token: token::Client<'static>,
    owner: Address,
    agent: Address,
    vendor: Address,
    stranger: Address,
}

fn setup() -> Fixture {
    let env = Env::default();
    env.mock_all_auths();
    env.ledger().set_timestamp(NOW);

    let contract_id = env.register(AgentBrake, ());
    let client = AgentBrakeClient::new(&env, &contract_id);

    let token_admin = Address::generate(&env);
    let sac = env.register_stellar_asset_contract_v2(token_admin);
    let token = token::Client::new(&env, &sac.address());

    let owner = Address::generate(&env);
    token::StellarAssetClient::new(&env, &sac.address()).mint(&owner, &10_000);

    Fixture {
        agent: Address::generate(&env),
        vendor: Address::generate(&env),
        stranger: Address::generate(&env),
        env,
        contract_id,
        client,
        token,
        owner,
    }
}

impl Fixture {
    fn create_budget(&self, total_cap: i128, per_tx_cap: i128) -> u64 {
        self.client.create_budget(
            &self.owner,
            &self.agent,
            &self.token.address,
            &total_cap,
            &per_tx_cap,
            &vec![&self.env, self.vendor.clone()],
            &(NOW + 3_600),
        )
    }
}

#[test]
fn happy_path_payment_moves_money_and_emits_receipt() {
    let f = setup();
    let id = f.create_budget(1_000, 100);
    assert_eq!(f.token.balance(&f.owner), 9_000); // 1_000 escrowed

    let spent = f.client.pay(&id, &f.vendor, &40);
    // events().all() covers only the most recent invocation: the pay call
    // emitted exactly one event from our contract, the Receipt.
    let events = f.env.events().all().filter_by_contract(&f.contract_id);
    assert_eq!(events.events().len(), 1);

    assert_eq!(spent, 40);
    assert_eq!(f.token.balance(&f.vendor), 40);
    assert_eq!(f.client.get_budget(&id).spent, 40);
}

#[test]
fn rejects_over_per_tx_cap() {
    let f = setup();
    let id = f.create_budget(1_000, 100);
    let res = f.client.try_pay(&id, &f.vendor, &101);
    assert_eq!(res, Err(Ok(Error::PerTxCapExceeded)));
    assert_eq!(f.token.balance(&f.vendor), 0);
}

#[test]
fn rejects_over_total_cap() {
    let f = setup();
    let id = f.create_budget(150, 100);
    f.client.pay(&id, &f.vendor, &100);
    // 51 is within the per-tx cap but would push spend to 151 > 150.
    let res = f.client.try_pay(&id, &f.vendor, &51);
    assert_eq!(res, Err(Ok(Error::TotalCapExceeded)));
    assert_eq!(f.token.balance(&f.vendor), 100);
}

#[test]
fn rejects_non_allowlisted_recipient() {
    let f = setup();
    let id = f.create_budget(1_000, 100);
    let res = f.client.try_pay(&id, &f.stranger, &10);
    assert_eq!(res, Err(Ok(Error::NotAllowlisted)));
    assert_eq!(f.token.balance(&f.stranger), 0);
}

#[test]
fn rejects_after_expiry() {
    let f = setup();
    let id = f.create_budget(1_000, 100);
    f.env.ledger().set_timestamp(NOW + 3_601);
    let res = f.client.try_pay(&id, &f.vendor, &10);
    assert_eq!(res, Err(Ok(Error::Expired)));
    assert_eq!(f.token.balance(&f.vendor), 0);
}

#[test]
fn close_budget_refunds_unspent_and_seals() {
    let f = setup();
    let id = f.create_budget(1_000, 100);
    f.client.pay(&id, &f.vendor, &40);

    let refunded = f.client.close_budget(&id);
    assert_eq!(refunded, 960);
    assert_eq!(f.token.balance(&f.owner), 9_960);

    let res = f.client.try_pay(&id, &f.vendor, &10);
    assert_eq!(res, Err(Ok(Error::BudgetClosed)));
}

#[test]
fn rejects_invalid_config() {
    let f = setup();
    // per-tx cap above total cap
    let res = f.client.try_create_budget(
        &f.owner,
        &f.agent,
        &f.token.address,
        &100,
        &101,
        &vec![&f.env, f.vendor.clone()],
        &(NOW + 3_600),
    );
    assert_eq!(res, Err(Ok(Error::InvalidConfig)));
    assert_eq!(f.token.balance(&f.owner), 10_000); // nothing escrowed
}
