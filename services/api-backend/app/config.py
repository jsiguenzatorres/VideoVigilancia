from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://vigilancia:vigilancia@postgres:5432/vigilancia"

    jwt_secret: str = "changeme-genera-una-clave-larga-y-aleatoria"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    api_cors_origins: str = "http://localhost:3000"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.api_cors_origins.split(",") if o.strip()]
