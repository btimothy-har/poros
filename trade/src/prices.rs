//! The daily prices in ClickHouse, which the engine only reads.

use chrono::NaiveDate;
use ureq::{Agent, http::Uri};

use crate::{api::agent, number::Number};

const OPEN: &str = "SELECT toString(open) FROM {database:Identifier}.daily_prices \
    WHERE security_id = {security:Int64} AND date = {day:Date} AND open IS NOT NULL \
    FORMAT TabSeparatedRaw";

pub struct Prices {
    agent: Agent,
    address: String,
    user: String,
    password: String,
    database: String,
}

impl Prices {
    /// `url` is `http://user:password@host:port/database`. The login is taken out of it, so that no message
    /// about the address can show it. An error never holds the address either.
    pub fn new(url: &str) -> Result<Self, &'static str> {
        const FORM: &str = "is not http://user:password@host:port/database, of letters and digits";
        let uri: Uri = url.parse().map_err(|_| FORM)?;
        let authority = uri.authority().ok_or(FORM)?.as_str();
        let (login, host) = authority.rsplit_once('@').ok_or(FORM)?;
        let (user, password) = login.split_once(':').ok_or(FORM)?;
        let database = uri.path().trim_matches('/');
        // An empty password would try a login that nobody meant to allow, and a `%40` is not decoded.
        if uri.scheme_str() != Some("http")
            || [user, password, host, database].contains(&"")
            || login.contains('%')
        {
            return Err(FORM);
        }
        // The rule of core/poros/warehouse/raw/tables: any address but the server's has its own.
        let database = match database {
            "poros" => "market_data".to_owned(),
            own => format!("{own}_market_data"),
        };
        Ok(Self {
            agent: agent(),
            address: format!("http://{host}/"),
            user: user.to_owned(),
            password: password.to_owned(),
            database,
        })
    }

    /// The open of a security on a day, exactly as the table has it.
    pub fn open(&self, security: i64, day: NaiveDate) -> Result<Number, String> {
        let failed = format!("the price of security {security} on {day} could not be read");
        // ClickHouse lets a GET change nothing, whoever asks.
        let mut answer = self
            .agent
            .get(&self.address)
            .header("X-ClickHouse-User", &self.user)
            .header("X-ClickHouse-Key", &self.password)
            .query("query", OPEN)
            .query("param_database", &self.database)
            .query("param_security", security.to_string())
            .query("param_day", day.to_string())
            .call()
            .map_err(|error| format!("{failed}: {error}"))?;
        if answer.status() != 200 {
            let code = answer.headers().get("X-ClickHouse-Exception-Code");
            let code = code.and_then(|code| code.to_str().ok()).unwrap_or("none");
            return Err(format!(
                "{failed}: ClickHouse answered {}, its code {code}",
                answer.status()
            ));
        }
        let rows = answer
            .body_mut()
            .read_to_string()
            .map_err(|error| format!("{failed}: {error}"))?;
        match rows.lines().collect::<Vec<_>>()[..] {
            [] => Err(format!("there is no price of security {security} on {day}")),
            [open] => open.parse().map_err(|error| format!("{failed}: {error}")),
            _ => Err(format!(
                "security {security} has more than one row on {day}"
            )),
        }
    }
}
