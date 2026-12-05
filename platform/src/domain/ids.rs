//! Platform identifiers: `<prefix>_<ULID>` as in contracts/platform/v1/common.schema.json.
use ulid::Ulid;

const CROCKFORD: &str = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

/// Mints a platform identifier with the given lowercase prefix.
pub fn mint(prefix: &str) -> String {
    format!("{prefix}_{}", Ulid::new())
}

/// True when `value` is `<prefix>_` followed by a valid ULID body.
pub fn is_valid_id(value: &str, prefix: &str) -> bool {
    match value
        .strip_prefix(prefix)
        .and_then(|rest| rest.strip_prefix('_'))
    {
        Some(body) => is_ulid_body(body),
        None => false,
    }
}

/// True for any platform identifier with a lowercase prefix.
pub fn is_any_id(value: &str) -> bool {
    match value.split_once('_') {
        Some((prefix, body)) => {
            !prefix.is_empty()
                && prefix.chars().all(|c| c.is_ascii_lowercase())
                && is_ulid_body(body)
        }
        None => false,
    }
}

fn is_ulid_body(body: &str) -> bool {
    body.len() == 26
        && body.starts_with(|c: char| ('0'..='7').contains(&c))
        && body.chars().all(|c| CROCKFORD.contains(c))
}

/// True for `sha256:` followed by 64 lowercase hex digits.
pub fn is_sha256_label(value: &str) -> bool {
    match value.strip_prefix("sha256:") {
        Some(hex) => hex.len() == 64 && hex.chars().all(|c| matches!(c, '0'..='9' | 'a'..='f')),
        None => false,
    }
}

/// True for a full 40-character lowercase git commit SHA.
pub fn is_commit_sha(value: &str) -> bool {
    value.len() == 40 && value.chars().all(|c| matches!(c, '0'..='9' | 'a'..='f'))
}

/// True for a usable X-Request-Id value supplied by a client.
pub fn is_correlation_id(value: &str) -> bool {
    (1..=128).contains(&value.len())
        && value
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.'))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn minted_ids_validate() {
        let run = mint("run");
        assert!(is_valid_id(&run, "run"));
        assert!(!is_valid_id(&run, "req"));
        assert!(is_any_id(&run));
    }

    #[test]
    fn fixture_ids_validate_and_bad_ids_do_not() {
        assert!(is_valid_id("run_01M92FPNH0GGZZV6JFWK115DQK", "run"));
        assert!(!is_valid_id("run_81M92FPNH0GGZZV6JFWK115DQK", "run")); // first char must be 0-7
        assert!(!is_valid_id("run_01M92FPNH0GGZZV6JFWK115DQ", "run")); // 25 chars
        assert!(!is_valid_id("run_01M92FPNH0GGZZV6JFWK115DQI", "run")); // I is not Crockford
    }

    #[test]
    fn hashes_and_correlation_ids() {
        assert!(is_sha256_label(&format!("sha256:{}", "a".repeat(64))));
        assert!(!is_sha256_label(&format!("sha256:{}", "A".repeat(64))));
        assert!(is_commit_sha(&"0".repeat(40)));
        assert!(is_correlation_id("abc-123"));
        assert!(!is_correlation_id("has space"));
        assert!(!is_correlation_id(""));
    }
}
