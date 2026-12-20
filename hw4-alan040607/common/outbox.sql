-- У каждого сервиса своя копия этой таблицы.
CREATE TABLE outbox (
    event_id UUID PRIMARY KEY,
    order_id UUID NOT NULL UNIQUE,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ
);

CREATE INDEX unsent_events ON outbox (created_at) WHERE sent_at IS NULL;
