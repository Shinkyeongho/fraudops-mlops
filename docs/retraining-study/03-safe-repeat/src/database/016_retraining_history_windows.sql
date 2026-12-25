-- Personal copy only. Extends the drafted retraining_history table (003) with what a repeated run must remember.
ALTER TABLE retraining_history
    ADD COLUMN request_id VARCHAR(128) NOT NULL COMMENT '재학습 요청 ID. 재시도해도 한 행만 쓴다' AFTER retraining_id,
    ADD COLUMN train_end DATETIME(6) NOT NULL COMMENT '이번 학습 구간의 끝(제외). 다음 실행의 신규 라벨 계산 기준',
    ADD COLUMN label_cutoff DATETIME(6) NOT NULL COMMENT '이번 실행이 쓴 라벨 마감 시각(UTC)',
    ADD COLUMN previous_run_id VARCHAR(128) NULL COMMENT '신규 라벨 시작점을 넘겨준 직전 완료 실행',
    ADD COLUMN settings JSON NOT NULL COMMENT '요청 시작 때 고정한 구간 설정',
    ADD COLUMN attempts INT UNSIGNED NOT NULL DEFAULT 1 COMMENT '첫 작업 시작 횟수(재시도 포함)',
    ADD COLUMN reason VARCHAR(64) NULL COMMENT '생략 사유 또는 실패 원인 코드',
    ADD COLUMN comparison_key CHAR(64) NULL COMMENT '비교 결과 폴더 키',
    ADD UNIQUE KEY uq_retraining_request (request_id),
    ADD KEY idx_retraining_completed (run_status, label_cutoff);
