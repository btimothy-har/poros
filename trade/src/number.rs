//! Exact numbers, which cross every border as a text.

use std::{fmt, str::FromStr};

use bigdecimal::BigDecimal;
use serde::{Deserialize, Deserializer, Serialize, Serializer, de::Error};

/// A decimal of any length. It is read from a plain text alone, never from a JSON number or `1E-18`,
/// and written as one.
#[derive(Clone, Debug, PartialEq)]
pub struct Number(BigDecimal);

impl FromStr for Number {
    type Err = String;

    fn from_str(text: &str) -> Result<Self, String> {
        let unsigned = text.strip_prefix('-').unwrap_or(text);
        let (whole, places) = unsigned.split_once('.').unwrap_or((unsigned, "0"));
        let digits = |part: &str| !part.is_empty() && part.bytes().all(|b| b.is_ascii_digit());
        if !(digits(whole) && digits(places)) {
            return Err(format!("{text:?} is not a plain decimal"));
        }
        BigDecimal::from_str(text)
            .map(Self)
            .map_err(|error| error.to_string())
    }
}

impl fmt::Display for Number {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.0.to_plain_string())
    }
}

impl Serialize for Number {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.collect_str(self)
    }
}

impl<'de> Deserialize<'de> for Number {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        String::deserialize(deserializer)?
            .parse()
            .map_err(D::Error::custom)
    }
}

#[cfg(test)]
mod tests {
    use super::Number;

    #[test]
    fn a_number_is_written_as_it_was_read() {
        for text in [
            "99999999999999999999.999999999999999999",
            "0.000000000000000001",
            "101.250000000000000000",
            "-2.5",
            "7",
        ] {
            let json = format!("{text:?}");
            let number: Number = serde_json::from_str(&json).unwrap();
            assert_eq!(serde_json::to_string(&number).unwrap(), json);
        }
    }

    #[test]
    fn what_is_not_a_text_with_a_plain_decimal_is_refused() {
        for json in [
            "1.5",
            r#""1E-18""#,
            r#""1.""#,
            r#"".5""#,
            r#""+1""#,
            r#""""#,
            r#""NaN""#,
        ] {
            assert!(
                serde_json::from_str::<Number>(json).is_err(),
                "{json} was taken"
            );
        }
    }
}
