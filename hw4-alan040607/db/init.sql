
CREATE ROLE orders_user LOGIN PASSWORD 'orders_pass';
CREATE ROLE payments_user LOGIN PASSWORD 'payments_pass';

CREATE DATABASE orders OWNER orders_user;
CREATE DATABASE payments OWNER payments_user;
REVOKE CONNECT ON DATABASE orders, payments FROM PUBLIC;
GRANT CONNECT ON DATABASE orders TO orders_user;
GRANT CONNECT ON DATABASE payments TO payments_user;

\connect orders
SET ROLE orders_user;
\i /schemas/orders.sql
\i /schemas/outbox.sql

\connect payments
SET ROLE payments_user;
\i /schemas/payments.sql
\i /schemas/outbox.sql
