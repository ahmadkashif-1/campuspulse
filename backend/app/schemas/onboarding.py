from pydantic import BaseModel, Field, field_validator

from backend.app.models import WhatsAppLanguage


class SchoolBrandingResponse(BaseModel):
    school_id: int
    name: str
    city: str
    tagline: str | None
    principal_name: str | None
    default_whatsapp_lang: WhatsAppLanguage
    logo_url: str | None


class SchoolBrandingUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    tagline: str | None = Field(default=None, max_length=300)
    principal_name: str | None = Field(default=None, max_length=160)
    default_whatsapp_lang: WhatsAppLanguage = WhatsAppLanguage.ENGLISH
    logo_url: str | None = Field(default=None, max_length=500)

    @field_validator("name", "city")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value

    @field_validator("tagline", "principal_name", "logo_url", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("logo_url")
    @classmethod
    def require_http_logo_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from urllib.parse import urlsplit

        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("Logo URL must be an absolute HTTP or HTTPS URL")
        return value


class ImportRowError(BaseModel):
    row: int
    message: str


class ImportSummary(BaseModel):
    created: int
    updated: int
    errors: list[ImportRowError]
