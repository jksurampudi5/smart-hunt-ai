from pathlib import Path
from pydantic_settings import BaseSettings


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    app_name: str = "SMART HUNT AI"
    environment: str = "local"
    db_path: Path = BASE_DIR / "data" / "smarthunt.db"
    resume_master_path: Path = BASE_DIR / "data" / "resume_master.json"
    canonical_resume_pdf: Path = BASE_DIR / "data" / "master_resume" / "jayakrishna_surampudi_data_engineer_3yoe.pdf"
    candidate_profile_path: Path = BASE_DIR / "data" / "candidate_profile.json"
    resumes_output_dir: Path = BASE_DIR / "data" / "resumes"
    generated_resumes_dir: Path = BASE_DIR / "data" / "generated_resumes"
    reports_output_dir: Path = BASE_DIR / "data" / "reports"

    # Local AI (Ollama) - 8GB RAM optimized
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_enabled: bool = False  # Enabled automatically when Ollama is running

    # External LLMs disabled by default (free-first)
    external_llm_enabled: bool = False

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
