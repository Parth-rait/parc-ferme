//! Provenance carried by every value: evidence class(es), native labels, caveat. Mode is a separate field.
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum EvidenceClass {
    Measured,
    Inferred,
    Modelled,
    Assumed,
    Cited,
    Documented,
    Illustrative,
    Screenshot,
    Synthetic,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Mode {
    ExAnte,
    ExPost,
    NotApplicable,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Provenance {
    pub evidence_class: Vec<EvidenceClass>,
    pub native_labels: Vec<String>,
    pub caveat: Option<String>,
}

impl Provenance {
    pub fn validate(&self) -> Result<(), String> {
        if self.evidence_class.is_empty() {
            return Err("provenance.evidence_class is empty".to_owned());
        }
        for (index, class) in self.evidence_class.iter().enumerate() {
            if self.evidence_class[..index].contains(class) {
                return Err(format!("provenance.evidence_class repeats {class:?}"));
            }
        }
        if self.native_labels.iter().any(|label| label.is_empty()) {
            return Err("provenance.native_labels has an empty label".to_owned());
        }
        if matches!(&self.caveat, Some(text) if text.is_empty()) {
            return Err("provenance.caveat is empty; use null".to_owned());
        }
        Ok(())
    }
}

/// A value together with its provenance, used where a bare number would otherwise appear.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Attributed<T> {
    pub value: T,
    pub provenance: Provenance,
}

/// A value that may be null, with the reason it is null (common.schema.json value_with_reason_*).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ValueWithReason<T> {
    pub value: Option<T>,
    pub reason: Option<String>,
}

impl<T> ValueWithReason<T> {
    pub fn check(&self, field: &str) -> Result<(), String> {
        match (&self.value, &self.reason) {
            (None, Some(reason)) if !reason.is_empty() => Ok(()),
            (None, _) => Err(format!("{field}: a null value needs a non-empty reason")),
            (Some(_), None) => Ok(()),
            (Some(_), Some(_)) => Err(format!("{field}: a set value must have a null reason")),
        }
    }
}

pub fn count_provenance() -> Provenance {
    Provenance {
        evidence_class: vec![EvidenceClass::Documented],
        native_labels: Vec::new(),
        caveat: Some(
            "Count of platform database rows. Rows come from contract fixtures and are not live observations of any system."
                .to_owned(),
        ),
    }
}

pub fn registry_provenance() -> Provenance {
    Provenance {
        evidence_class: vec![EvidenceClass::Documented],
        native_labels: Vec::new(),
        caveat: Some(
            "Platform registry statement. No adapter is implemented yet, so no live state was observed."
                .to_owned(),
        ),
    }
}

pub fn probe_provenance() -> Provenance {
    Provenance {
        evidence_class: vec![EvidenceClass::Measured],
        native_labels: Vec::new(),
        caveat: Some("Live probe of the platform database at request time.".to_owned()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn value_with_reason_rules() {
        let set: ValueWithReason<String> = ValueWithReason {
            value: Some("x".into()),
            reason: None,
        };
        assert!(set.check("f").is_ok());
        let null_ok: ValueWithReason<String> = ValueWithReason {
            value: None,
            reason: Some("why".into()),
        };
        assert!(null_ok.check("f").is_ok());
        let null_bad: ValueWithReason<String> = ValueWithReason {
            value: None,
            reason: None,
        };
        assert!(null_bad.check("f").is_err());
        let both: ValueWithReason<String> = ValueWithReason {
            value: Some("x".into()),
            reason: Some("y".into()),
        };
        assert!(both.check("f").is_err());
    }

    #[test]
    fn provenance_needs_a_class() {
        let empty = Provenance {
            evidence_class: vec![],
            native_labels: vec![],
            caveat: None,
        };
        assert!(empty.validate().is_err());
        assert!(count_provenance().validate().is_ok());
    }
}
