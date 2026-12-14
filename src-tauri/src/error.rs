use serde::Serialize;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum AppError {
    #[error("خطأ في قاعدة البيانات: {0}")]
    Database(#[from] rusqlite::Error),

    #[error("خطأ في نظام الملفات: {0}")]
    Io(#[from] std::io::Error),

    #[error("خطأ في الاتصال بالشبكة: {0}")]
    Network(#[from] reqwest::Error),

    #[error("خطأ في تحليل البيانات (JSON): {0}")]
    Json(#[from] serde_json::Error),

    #[allow(dead_code)]
    #[error("أداة مفقودة: {0}")]
    ToolMissing(String),

    #[allow(dead_code)]
    #[error("خطأ في محرك التنزيل: {0}")]
    Downloader(String),

    #[allow(dead_code)]
    #[error("خطأ في الإعدادات: {0}")]
    Settings(String),

    #[error("{0}")]
    Custom(String),
}

impl From<String> for AppError {
    fn from(s: String) -> Self {
        AppError::Custom(s)
    }
}

impl From<&str> for AppError {
    fn from(s: &str) -> Self {
        AppError::Custom(s.to_string())
    }
}

impl Serialize for AppError {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: serde::Serializer,
    {
        serializer.serialize_str(&self.to_string())
    }
}

pub type AppResult<T> = Result<T, AppError>;
