-- Demo database, created fresh on every stack reset (data lives on a tmpfs).
CREATE TABLE items (
    id    bigserial PRIMARY KEY,
    name  text NOT NULL,
    price numeric(10, 2) NOT NULL,
    note  text,
    created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO items (name, price, note)
SELECT 'item-' || g, (g % 97) + 0.99, repeat('x', 400) FROM generate_series(1, 2000) AS g;
