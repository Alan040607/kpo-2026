CREATE TABLE accounts (
    user_id BIGINT PRIMARY KEY CHECK (user_id > 0),
    balance BIGINT NOT NULL DEFAULT 0 CHECK (balance >= 0)
);

CREATE TABLE inbox (
    event_id UUID PRIMARY KEY,
    order_id UUID NOT NULL,
    user_id BIGINT NOT NULL CHECK (user_id > 0),
    amount BIGINT NOT NULL CHECK (amount > 0),
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at TIMESTAMPTZ
);

CREATE INDEX pending_payments ON inbox (received_at) WHERE processed_at IS NULL;

-- Даже если у повтора другой event_id, второй платёж на этот заказ создать нельзя.
CREATE TABLE payments (
    order_id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL,
    amount BIGINT NOT NULL CHECK (amount > 0),
    result TEXT NOT NULL CHECK (result IN ('PENDING', 'SUCCESS', 'NO_ACCOUNT', 'INSUFFICIENT_FUNDS'))
);
