//! SI canonical values with the original native value and unit kept beside them.
use serde::{Deserialize, Serialize};
use thiserror::Error;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct NativeQuantity {
    pub value: f64,
    pub unit: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Quantity {
    pub si_value: f64,
    pub si_unit: String,
    pub native: Option<NativeQuantity>,
}

#[derive(Debug, Clone, PartialEq, Error)]
pub enum UnitError {
    #[error("unsupported native unit {0:?}")]
    Unsupported(String),
    #[error("value {0} is not finite")]
    NotFinite(f64),
}

/// Converts a native value to its SI value and SI unit.
pub fn to_si(value: f64, unit: &str) -> Result<(f64, &'static str), UnitError> {
    if !value.is_finite() {
        return Err(UnitError::NotFinite(value));
    }
    let converted = match unit {
        "J" => (value, "J"),
        "kJ" => (value * 1.0e3, "J"),
        "MJ" => (value * 1.0e6, "J"),
        "kWh" => (value * 3.6e6, "J"),
        "W" => (value, "W"),
        "kW" => (value * 1.0e3, "W"),
        "K" => (value, "K"),
        "degC" => (value + 273.15, "K"),
        "m/s" => (value, "m/s"),
        "km/h" => (value / 3.6, "m/s"),
        "s" => (value, "s"),
        "ms" => (value * 1.0e-3, "s"),
        "m" => (value, "m"),
        "km" => (value * 1.0e3, "m"),
        other => return Err(UnitError::Unsupported(other.to_owned())),
    };
    Ok(converted)
}

impl Quantity {
    pub fn from_native(value: f64, unit: &str) -> Result<Self, UnitError> {
        let (si_value, si_unit) = to_si(value, unit)?;
        Ok(Quantity {
            si_value,
            si_unit: si_unit.to_owned(),
            native: Some(NativeQuantity {
                value,
                unit: unit.to_owned(),
            }),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(a: f64, b: f64) -> bool {
        (a - b).abs() < 1e-9 * b.abs().max(1.0)
    }

    #[test]
    fn converts_to_si() {
        assert!(close(to_si(1.5, "MJ").unwrap().0, 1.5e6));
        assert!(close(to_si(25.0, "degC").unwrap().0, 298.15));
        assert!(close(to_si(2.5, "kW").unwrap().0, 2500.0));
        assert!(close(to_si(36.0, "km/h").unwrap().0, 10.0));
        assert_eq!(to_si(1.0, "MJ").unwrap().1, "J");
    }

    #[test]
    fn keeps_native_value_and_unit() {
        let q = Quantity::from_native(4.0, "MJ").unwrap();
        assert_eq!(q.si_unit, "J");
        assert_eq!(q.native.as_ref().unwrap().unit, "MJ");
        assert_eq!(q.native.as_ref().unwrap().value, 4.0);
    }

    #[test]
    fn rejects_unknown_and_non_finite() {
        assert_eq!(
            to_si(1.0, "furlong"),
            Err(UnitError::Unsupported("furlong".to_owned()))
        );
        assert!(matches!(to_si(f64::NAN, "J"), Err(UnitError::NotFinite(_))));
    }
}
