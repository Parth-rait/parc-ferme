//! X-Request-Id: echo a valid client id, otherwise mint a bare ULID. The id is also available to error bodies.
use axum::{extract::Request, http::HeaderValue, middleware::Next, response::Response};
use ulid::Ulid;

use crate::domain::ids::is_correlation_id;

pub const REQUEST_ID_HEADER: &str = "x-request-id";

tokio::task_local! {
    static REQUEST_ID: String;
}

pub fn current_request_id() -> String {
    REQUEST_ID.try_with(|id| id.clone()).unwrap_or_default()
}

pub async fn request_id(request: Request, next: Next) -> Response {
    let id = request
        .headers()
        .get(REQUEST_ID_HEADER)
        .and_then(|value| value.to_str().ok())
        .filter(|value| is_correlation_id(value))
        .map(str::to_owned)
        .unwrap_or_else(|| Ulid::new().to_string());
    let mut response = REQUEST_ID.scope(id.clone(), next.run(request)).await;
    if let Ok(value) = HeaderValue::from_str(&id) {
        response.headers_mut().insert(REQUEST_ID_HEADER, value);
    }
    response
}
