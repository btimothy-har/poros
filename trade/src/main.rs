//! The engine. So far it is a trial of its two borders and has no rule of trading: it reads one plan
//! through Django's API, one price from ClickHouse, and writes one event back.

mod api;
mod number;
mod prices;

use std::{env, process::ExitCode};

use chrono::NaiveDate;

use api::{Api, PriceRead, PriceReadKind};
use prices::Prices;

const USAGE: &str = "usage: poros-trade --plan NUMBER --day YYYY-MM-DD";

fn main() -> ExitCode {
    match run() {
        Ok(done) => {
            println!("{done}");
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("poros-trade: {error}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<String, String> {
    let (plan, day) = asked().ok_or(USAGE)?;
    let api = Api::new(&setting("POROS_API_URL")?, setting("POROS_API_TOKEN")?);
    let prices = Prices::new(&setting("POROS_ENGINE_CLICKHOUSE_URL")?)
        .map_err(|error| format!("POROS_ENGINE_CLICKHOUSE_URL {error}"))?;

    let plan = api.read_plan(plan)?;
    let open = prices.open(plan.security, day)?;
    let event = PriceRead {
        kind: PriceReadKind::PriceRead,
        day,
        open,
        target: plan.target,
    };
    let written = api.write_event(plan.id, &event)?;
    Ok(format!(
        "plan {}: wrote event {}, the open of security {} on {day}",
        plan.id, written.id, plan.security
    ))
}

fn asked() -> Option<(i64, NaiveDate)> {
    let words: Vec<String> = env::args().skip(1).collect();
    match &words.iter().map(String::as_str).collect::<Vec<_>>()[..] {
        ["--plan", plan, "--day", day] => Some((plan.parse().ok()?, day.parse().ok()?)),
        _ => None,
    }
}

/// An error names the variable and never its value, which can hold a secret.
fn setting(name: &str) -> Result<String, String> {
    env::var(name)
        .ok()
        .filter(|value| !value.is_empty())
        .ok_or(format!("{name} is not set"))
}
