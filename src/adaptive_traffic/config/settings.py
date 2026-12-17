"""
Configuration management using Pydantic Settings
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Adaptive Traffic Signal Timer"
    app_version: str = "1.0.0"
    debug: bool = Field(default=False, description="Enable debug mode")
    environment: str = Field(
        default="development", description="Environment: development, staging, production"
    )

    # API Server
    api_host: str = Field(default="0.0.0.0", description="API server host")
    api_port: int = Field(default=8000, description="API server port")
    api_workers: int = Field(
        default=1, description="Single worker keeps shared NTCIP adapter state deterministic"
    )
    api_reload: bool = Field(default=False, description="Enable auto-reload in development")

    # Streamlit Dashboard
    dashboard_host: str = Field(default="0.0.0.0", description="Dashboard host")
    dashboard_port: int = Field(default=8501, description="Dashboard port")

    # Database
    database_url: str = Field(
        default="sqlite+aiosqlite:///./adaptive_traffic.db", description="Database connection URL"
    )
    database_echo: bool = Field(default=False, description="Echo SQL queries")

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0", description="Redis connection URL")
    redis_max_connections: int = Field(default=10, description="Max Redis connections")

    # Computer Vision / ML
    yolo_model_path: str = Field(default="yolov8n.pt", description="YOLO model path")
    yolo_confidence_threshold: float = Field(default=0.5, description="YOLO confidence threshold")
    yolo_iou_threshold: float = Field(default=0.45, description="YOLO IoU threshold")
    device: str = Field(default="auto", description="Device: auto, cpu, cuda, mps")
    batch_size: int = Field(default=1, description="Inference batch size")

    # Traffic Simulation
    simulation_enabled: bool = Field(default=True, description="Enable traffic simulation")
    simulation_time: int = Field(default=300, description="Simulation time in seconds")
    num_signals: int = Field(default=4, description="Number of traffic signals")
    default_green_time: int = Field(default=20, description="Default green light duration")
    default_yellow_time: int = Field(default=5, description="Default yellow light duration")
    default_red_time: int = Field(default=150, description="Default red light duration")

    # Signal Control
    controller_type: str = Field(
        default="fixed",
        description="Legacy dormant controller only; live path uses policy ports (fixed/webster)",
    )
    min_green_time: int = Field(default=10, description="Minimum green time (seconds)")
    max_green_time: int = Field(default=60, description="Maximum green time (seconds)")
    detection_time: int = Field(default=5, description="Detection time before green (seconds)")

    # Monitoring
    prometheus_enabled: bool = Field(default=True, description="Enable Prometheus metrics")
    prometheus_port: int = Field(default=9090, description="Prometheus metrics port")
    log_level: str = Field(default="INFO", description="Logging level")
    log_format: str = Field(default="json", description="Log format: json, text")

    # Security
    secret_key: str = Field(default="change-me-in-production", description="Secret key for JWT")
    api_key: str = Field(
        default="", description="Required X-API-Key for control endpoints in production"
    )
    allow_direct_timing: bool = Field(
        default=False, description="Allow direct timing writes in production; prefer leased CLI"
    )
    trusted_cosign_identities: list[str] = Field(
        default_factory=list,
        description="Allowlisted cosign certificate identities for field leases (production)",
    )
    cosign_oidc_issuer: str = Field(
        default="https://token.actions.githubusercontent.com",
        description="Pinned OIDC issuer for keyless cosign verification (production)",
    )
    access_token_expire_minutes: int = Field(default=30, description="Access token expiry")
    cors_origins: list[str] = Field(default=["*"], description="CORS allowed origins")

    # External Services
    sentry_dsn: str | None = Field(default=None, description="Sentry DSN for error tracking")
    grafana_url: str | None = Field(default=None, description="Grafana URL")
    grafana_api_key: str | None = Field(default=None, description="Grafana API key")

    # File Storage
    data_dir: str = Field(default="./data", description="Data directory")
    models_dir: str = Field(default="./data/models", description="Models directory")
    logs_dir: str = Field(default="./logs", description="Logs directory")

    # NTCIP / J2735 V2X
    ntcip_controller_ip: str = Field(default="127.0.0.1", description="NTCIP controller IP")
    ntcip_stmp_port: int = Field(default=5000, description="NTCIP STMP port")
    ntcip_snmp_port: int = Field(default=161, description="NTCIP SNMP port")
    ntcip_community: str = Field(default="public", description="SNMP community string")
    ntcip_snmp_community: str = Field(
        default="public", description="SNMP community string (v2c only)"
    )
    ntcip_snmp_version: int = Field(default=3, description="SNMP version for field deployments: 3")
    ntcip_snmp_user: str = Field(default="", description="SNMPv3 USM user")
    ntcip_snmp_auth_key: str = Field(default="", description="SNMPv3 auth key (env only)")
    ntcip_snmp_priv_key: str = Field(default="", description="SNMPv3 privacy key (env only)")
    ntcip_snmp_auth_protocol: str = Field(default="SHA512", description="SHA|SHA256|SHA512")
    ntcip_snmp_priv_protocol: str = Field(default="AES256", description="AES|AES256")
    ntcip_timeout: float = Field(default=5.0, description="NTCIP request timeout (seconds)")
    ntcip_max_retries: int = Field(default=3, description="NTCIP max retries")
    ntcip_phase_mapping: dict = Field(
        default={"north": 1, "south": 2, "east": 3, "west": 4},
        description="Direction to NTCIP phase number mapping",
    )
    ntcip_detector_mapping: dict = Field(
        default={"1": "north", "2": "south", "3": "east", "4": "west"},
        description="Detector ID to direction mapping",
    )
    ntcip_transport: str = Field(default="both", description="NTCIP transport: stmp, snmp, both")

    # J2735 V2X
    j2735_bsm_port: int = Field(default=1735, description="J2735 BSM receive port")
    j2735_bind_ip: str = Field(
        default="127.0.0.1",
        description="J2735 BSM receive bind address (set the interface IP for field V2X)",
    )
    j2735_spat_port: int = Field(default=1736, description="J2735 SPAT transmit port")
    j2735_broadcast_ip: str = Field(default="255.255.255.255", description="J2735 broadcast IP")
    j2735_tx_power_dbm: int = Field(default=20, description="J2735 transmit power dBm")
    j2735_transmit_interval: float = Field(
        default=0.1, description="J2735 SPAT transmit interval (seconds)"
    )
    j2735_max_bsm_age: float = Field(
        default=1.0, description="Max BSM age for queue refinement (seconds)"
    )

    # City Profile
    city_profile: str = Field(
        default="tier2_default", description="City profile: mumbai, delhi, bangalore, tier2_default"
    )


def validate_production_profile(settings: Settings) -> list[str]:
    """Fail-closed checks for a production profile. Empty list means safe to run."""
    if settings.environment != "production":
        return []
    problems: list[str] = []
    if not settings.secret_key or settings.secret_key == "change-me-in-production":
        problems.append("secret_key must be set to a unique value")
    elif len(settings.secret_key) < 32:
        problems.append("secret_key must be at least 32 characters")
    if not settings.api_key or len(settings.api_key) < 16:
        problems.append("api_key must be at least 16 characters")
    if not settings.cors_origins or "*" in settings.cors_origins:
        problems.append("cors_origins must list explicit origins in production")
    if settings.allow_direct_timing:
        problems.append("allow_direct_timing must be false in production; use the leased CLI")
    if settings.controller_type.lower() in {"dqn", "fuzzy"}:
        problems.append("dormant dqn/fuzzy controllers are not approved for production")
    transport = (settings.ntcip_transport or "").lower()
    if transport in ("both", "snmp"):
        if settings.ntcip_snmp_version != 3:
            problems.append("ntcip_snmp_version must be 3 in production")
        elif not (
            settings.ntcip_snmp_user
            and settings.ntcip_snmp_auth_key
            and settings.ntcip_snmp_priv_key
        ):
            problems.append("SNMPv3 user/auth/priv keys are required in production")
    return problems


def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings()


# Global settings instance
settings = get_settings()
