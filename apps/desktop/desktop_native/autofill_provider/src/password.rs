use std::sync::Arc;

#[cfg(feature = "napi")]
use napi_derive::napi;
use serde::{Deserialize, Serialize};

use crate::{BitwardenError, Callback};

/// Interactive AutoFill request from the macOS credential extension.
#[cfg_attr(feature = "napi", napi(object, namespace = "autofill"))]
#[cfg_attr(feature = "uniffi", derive(uniffi::Record))]
#[derive(Serialize, Deserialize, Debug)]
pub struct PasswordRequest {
    /// Exact HTTPS origin selected by AuthenticationServices.
    pub origin: String,
    /// Code displayed in the requesting extension.
    pub code: String,
    /// Identity chosen in the operating system, if present.
    pub record: Option<String>,
}

/// One login approved for the current request.
#[cfg_attr(feature = "napi", napi(object, namespace = "autofill"))]
#[cfg_attr(feature = "uniffi", derive(uniffi::Record))]
#[derive(Serialize, Deserialize)]
pub struct PasswordResponse {
    /// Selected account name.
    pub username: String,
    /// Password to return to AuthenticationServices.
    pub password: String,
}

/// One-shot response to an interactive request.
#[cfg_attr(feature = "uniffi", uniffi::export(with_foreign))]
pub trait PasswordCallback: Send + Sync {
    /// Complete the request.
    fn on_complete(&self, credential: PasswordResponse);
    /// Fail a dismissed or unavailable request.
    fn on_error(&self, error: BitwardenError);
}

impl Callback for Arc<dyn PasswordCallback> {
    fn complete(&self, response: serde_json::Value) -> Result<(), serde_json::Error> {
        self.as_ref().on_complete(serde_json::from_value(response)?);
        Ok(())
    }
    fn error(&self, error: BitwardenError) {
        self.as_ref().on_error(error);
    }
}

#[cfg(test)]
impl PasswordCallback for crate::TimedCallback<PasswordResponse> {
    fn on_complete(&self, credential: PasswordResponse) {
        self.send(Ok(credential));
    }
    fn on_error(&self, error: BitwardenError) {
        self.send(Err(error));
    }
}
