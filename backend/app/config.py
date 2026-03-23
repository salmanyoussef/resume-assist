from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),  # backend/.env or project root .env
        env_file_encoding="utf-8",
        extra="ignore",
    )

    embedding_provider: str = "openai"
    openai_api_key: str = ""
    cohere_api_key: str = ""
    openai_model: str = "gpt-4o"
    weaviate_url: str = "http://localhost:18080"
    weaviate_grpc_port: int = 15051
    # Reuse one TCP/gRPC connection across requests (much faster than connect per call)
    weaviate_reuse_connection: bool = True
    dspy_log_history: bool = False
    dspy_log_history_n: int = 1
    dspy_log_rlm_trajectory: bool = False

    # Hybrid retrieval: re-rank by experience type so small items (e.g. certificates)
    # don't dominate substantive roles (jobs, projects). Fetches extra candidates then trims.
    retrieval_type_boost: bool = True
    retrieval_overfetch_multiplier: int = 3
    retrieval_max_candidates: int = 80
    # Multipliers applied to hybrid score (relative emphasis; tune via .env)
    retrieval_weight_job: float = 1.12
    retrieval_weight_project: float = 1.06
    retrieval_weight_education: float = 0.9
    retrieval_weight_competition: float = 0.93
    retrieval_weight_certificate: float = 0.76
    retrieval_weight_other: float = 0.9

    # Resume RLM: minimum items returned per retrieve() call (agent cannot "under-sample").
    # When rlm_params_mode is fixed, these are used as-is (after safety clamp). When heuristic or agent,
    # they are ignored for the live run (see RLM_PARAMS_MODE).
    rlm_retrieval_min_k: int = 15
    rlm_retrieval_max_k: int = 28
    rlm_max_iterations: int = 20
    rlm_max_llm_calls: int = 36
    # fixed | heuristic | agent — agent uses one small JSON completion (rlm_params_agent_model)
    rlm_params_mode: str = "fixed"
    rlm_params_agent_model: str = "gpt-4o-mini"

    def get_embedding_api_key(self) -> str:
        if self.embedding_provider == "openai":
            return self.openai_api_key
        if self.embedding_provider == "cohere":
            return self.cohere_api_key
        return ""


settings = Settings()
