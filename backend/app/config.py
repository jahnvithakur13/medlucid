from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite:///./medlucid.db"
    jwt_secret_key: str = "dev_secret_change_me"
    # Refuse to start with the placeholder secret unless explicitly allowed (local hacking only).
    # Optional HTTP NMC verifier (see app/nmc.py for the JSON contract). Empty = use data/nmc_registry.csv only.
    # Patient health chat (add-on). Get a key at https://console.anthropic.com. Empty = the bot says it is not set up.
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    # Or use any OpenAI-compatible provider (Groq, OpenRouter, OpenAI, ...): healthbot_provider="openai"
    healthbot_provider: str = "anthropic"          # anthropic | openai
    healthbot_api_key: str = ""                    # key for the openai-compatible provider
    healthbot_base_url: str = "https://api.groq.com/openai/v1"
    healthbot_model: str = ""                      # empty = claude-haiku-5-5 for anthropic; REQUIRED for openai-compatible
    healthbot_messages_per_10min: int = 20
    # "registry": auto-verify doctors against the registry service (demo).  "manual": real mode — the doctor uploads a
    # registration certificate + photo ID and an admin approves after checking the NMC / State Medical Council register.
    doctor_verification: str = "registry"
    nmc_verify_url: str = ""
    nmc_verify_key: str = ""   # sent as X-API-Key to the registry service
    allow_insecure_dev_secret: bool = False
    # Comma-separated browser origins allowed to call the API (the built UI is same-origin and needs none).
    cors_origins: str = "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://localhost:5173"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440

    # --- OTP (second step of every login / signup) ---
    otp_expire_minutes: int = 5
    otp_max_attempts: int = 5
    otp_resend_cooldown_seconds: int = 30
    # Local demo only: also return the code in the API response and show it in the UI.
    # NEVER enable in a real deployment.
    otp_dev_mode: bool = False
    # Real delivery: set smtp_host (+ credentials). If unset, the code is only printed to the server log.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    # SMS via YOUR OWN PHONE: install "SMS Gateway for Android" (sms-gate.app), enable Local Server, and put the
    # phone's address here, e.g. http://192.168.1.5:8080 (phone and laptop on the same Wi-Fi). Free apart from your SIM plan.
    sms_gateway_url: str = ""
    sms_gateway_user: str = ""
    sms_gateway_password: str = ""
    twilio_account_sid: str = ""   # SMS via Twilio (https://www.twilio.com); empty = SMS OTP unavailable
    twilio_auth_token: str = ""
    twilio_from: str = ""          # your Twilio number in +E.164 form
    smtp_from: str = "MedLucid <no-reply@medlucid.local>"

    class Config:
        env_file = ".env"


settings = Settings()

if settings.jwt_secret_key in ("dev_secret_change_me", "replace_this_with_a_real_random_secret") \
        and not settings.allow_insecure_dev_secret:
    raise RuntimeError(
        "JWT_SECRET_KEY is unset or a placeholder. Put a random value in backend/.env "
        "(python -c \"import secrets; print(secrets.token_hex(32))\")."
    )
