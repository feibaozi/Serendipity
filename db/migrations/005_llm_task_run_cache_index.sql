CREATE INDEX IF NOT EXISTS idx_llm_task_run_payload_hash
ON llm_task_run(payload_hash, status, created_at);
